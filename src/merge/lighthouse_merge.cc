/*
    This file is part of Lighthouse, a fork of darktable.

    Lighthouse is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.
*/

// lighthouse-merge: combine several pictures into one, for the engine's merge_images tool.
//
//   lighthouse-merge hdr  OUT [--key=value ...] IN1 IN2 ...   an exposure bracket becomes one picture with the detail of all of them
//   lighthouse-merge pano OUT [--key=value ...] IN1 IN2 ...   overlapping pictures are stitched into a panorama
//
// options, all numbers (1/0 for on/off): hdr: align, contrast, saturation, exposure, quality; pano: confidence, crop, scans, quality
//
// OUT is a .jpg, .png or .tif. On success it prints {"width":W,"height":H,"inputs":N} and exits 0. On failure it
// prints a sentence a person can read to stderr and exits non-zero (2: the pictures cannot be combined, 1: other).
// It is a separate program so the engine itself does not depend on OpenCV.

#include <opencv2/core.hpp>
#include <opencv2/imgcodecs.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/photo.hpp>
#include <opencv2/stitching.hpp>

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <map>
#include <string>
#ifdef _WIN32
#include <windows.h>
#endif
#include <vector>

static int fail(const int code, const std::string &msg)
{
  fprintf(stderr, "%s\n", msg.c_str());
  return code;
}

// --key=value options from the command line
static std::map<std::string, double> g_opt;
static double opt(const char *key, const double fallback)
{
  const auto it = g_opt.find(key);
  return it == g_opt.end() ? fallback : it->second;
}

static std::string lower_ext(const std::string &p)
{
  const size_t dot = p.find_last_of('.');
  std::string e = dot == std::string::npos ? "" : p.substr(dot + 1);
  std::transform(e.begin(), e.end(), e.begin(), [](unsigned char c) { return (char)tolower(c); });
  return e;
}

// paths arrive as UTF-8; on Windows OpenCV's own file functions take the ANSI code page, so the bytes are moved with the
// wide C library and OpenCV only encodes and decodes in memory
static FILE *open_file(const std::string &path, const char *mode)
{
#ifdef _WIN32
  auto wide = [](const std::string &u) {
    int n = MultiByteToWideChar(CP_UTF8, 0, u.c_str(), -1, nullptr, 0);
    std::wstring w(n > 0 ? n : 1, L'\0');
    if(n > 0) MultiByteToWideChar(CP_UTF8, 0, u.c_str(), -1, &w[0], n);
    return w;
  };
  return _wfopen(wide(path).c_str(), wide(mode).c_str());
#else
  return fopen(path.c_str(), mode);
#endif
}

static cv::Mat read_image(const std::string &path)
{
  FILE *f = open_file(path, "rb");
  if(!f) return cv::Mat();
  std::vector<uchar> buf;
  uchar chunk[1 << 16];
  size_t n;
  while((n = fread(chunk, 1, sizeof chunk, f)) > 0) buf.insert(buf.end(), chunk, chunk + n);
  fclose(f);
  return buf.empty() ? cv::Mat() : cv::imdecode(buf, cv::IMREAD_COLOR);
}

static bool write_image(const std::string &path, const cv::Mat &m, const std::vector<int> &params)
{
  const size_t dot = path.find_last_of('.');
  const std::string ext = dot == std::string::npos ? ".jpg" : path.substr(dot);
  std::vector<uchar> buf;
  if(!cv::imencode(ext, m, buf, params)) return false;
  FILE *f = open_file(path, "wb");
  if(!f) return false;
  const bool ok = fwrite(buf.data(), 1, buf.size(), f) == buf.size();
  return fclose(f) == 0 && ok;
}

// write 8 bit data as is; 16 bit only to a format that keeps it
static bool save(const std::string &out, const cv::Mat &bgr8, const cv::Mat &bgr16)
{
  const std::string e = lower_ext(out);
  if((e == "png" || e == "tif" || e == "tiff") && !bgr16.empty()) return write_image(out, bgr16, {});
  std::vector<int> p;
  if(e == "jpg" || e == "jpeg") p = { cv::IMWRITE_JPEG_QUALITY, (int)opt("quality", 95) };
  return write_image(out, bgr8, p);
}

// exposure fusion (Mertens, Malik and Kautz): each pixel is taken from the exposure where it has the best contrast,
// saturation and exposure, blended through a Laplacian pyramid so there are no seams. No camera response curve is
// needed, so it works on the JPEGs the engine develops and gives a natural, tone-mapped result.
static int do_hdr(const std::string &out, std::vector<cv::Mat> &imgs)
{
  for(size_t i = 1; i < imgs.size(); i++)
    if(imgs[i].size() != imgs[0].size()) cv::resize(imgs[i], imgs[i], imgs[0].size(), 0, 0, cv::INTER_AREA);
  // a handheld bracket moves a little between shots: shift each picture onto the first (median threshold bitmaps)
  if(opt("align", 1) >= 0.5)
  {
    cv::Ptr<cv::AlignMTB> align = cv::createAlignMTB();
    align->process(imgs, imgs);
  }
  cv::Mat fused;
  cv::createMergeMertens((float)opt("contrast", 1.0), (float)opt("saturation", 1.0), (float)opt("exposure", 0.0))->process(imgs, fused);          // float, 0..1 (may overshoot a little)
  cv::Mat out8, out16;
  fused.convertTo(out8, CV_8UC3, 255.0);
  fused.convertTo(out16, CV_16UC3, 65535.0);
  if(!save(out, out8, out16)) return fail(1, "could not write the merged picture");
  printf("{\"width\":%d,\"height\":%d,\"inputs\":%zu}\n", out8.cols, out8.rows, imgs.size());
  return 0;
}

// the stitcher leaves black where the pictures do not reach; cut to a rectangle with no black in it
static cv::Rect auto_crop(const cv::Mat &pano)
{
  cv::Mat gray, valid;
  cv::cvtColor(pano, gray, cv::COLOR_BGR2GRAY);
  cv::threshold(gray, valid, 3, 255, cv::THRESH_BINARY);
  cv::morphologyEx(valid, valid, cv::MORPH_CLOSE, cv::getStructuringElement(cv::MORPH_RECT, cv::Size(5, 5)));
  cv::Rect r(0, 0, valid.cols, valid.rows);
  const auto bad = [&](const cv::Rect &line) { return line.area() > 0 && cv::countNonZero(valid(line)) < line.area() * 0.995; };
  int guard = valid.cols + valid.rows;
  while(r.width > 16 && r.height > 16 && guard-- > 0)
  {
    bool moved = false;
    if(bad(cv::Rect(r.x, r.y, r.width, 1))) { r.y++; r.height--; moved = true; }
    if(r.height > 16 && bad(cv::Rect(r.x, r.y + r.height - 1, r.width, 1))) { r.height--; moved = true; }
    if(bad(cv::Rect(r.x, r.y, 1, r.height))) { r.x++; r.width--; moved = true; }
    if(r.width > 16 && bad(cv::Rect(r.x + r.width - 1, r.y, 1, r.height))) { r.width--; moved = true; }
    if(!moved) break;
  }
  return r;
}

static int do_pano(const std::string &out, std::vector<cv::Mat> &imgs)
{
  cv::Ptr<cv::Stitcher> st = cv::Stitcher::create(opt("scans", 0) >= 0.5 ? cv::Stitcher::SCANS : cv::Stitcher::PANORAMA);
  st->setPanoConfidenceThresh(opt("confidence", 0.6));
  cv::Mat pano;
  const cv::Stitcher::Status s = st->stitch(imgs, pano);
  if(s == cv::Stitcher::ERR_NEED_MORE_IMGS)
    return fail(2, "the pictures do not overlap enough to be joined (each should share about a third with the next)");
  if(s == cv::Stitcher::ERR_HOMOGRAPHY_EST_FAIL)
    return fail(2, "could not line the pictures up: they need more in common, or too little of the scene is detailed");
  if(s == cv::Stitcher::ERR_CAMERA_PARAMS_ADJUST_FAIL)
    return fail(2, "could not work out the camera positions for these pictures");
  if(s != cv::Stitcher::OK || pano.empty()) return fail(1, "stitching failed");
  if(opt("crop", 1) >= 0.5)
  {
    const cv::Rect box = auto_crop(pano);
    pano = pano(box).clone();
  }
  if(!save(out, pano, cv::Mat())) return fail(1, "could not write the panorama");
  printf("{\"width\":%d,\"height\":%d,\"inputs\":%zu}\n", pano.cols, pano.rows, imgs.size());
  return 0;
}

static int run(int argc, char **argv)
{
  if(argc < 5) return fail(1, "usage: lighthouse-merge hdr|pano OUT [--key=value ...] IN1 IN2 [IN3 ...]");
  const std::string mode = argv[1], out = argv[2];
  std::vector<cv::Mat> imgs;
  for(int i = 3; i < argc; i++)
  {
    if(!strncmp(argv[i], "--", 2) && strchr(argv[i], '='))
    {
      std::string kv = argv[i] + 2;
      g_opt[kv.substr(0, kv.find('='))] = atof(kv.c_str() + kv.find('=') + 1);
      continue;
    }
    cv::Mat m = read_image(argv[i]);
    if(m.empty()) return fail(1, std::string("could not read ") + argv[i]);
    imgs.push_back(m);
  }
  try
  {
    if(mode == "hdr") return do_hdr(out, imgs);
    if(mode == "pano") return do_pano(out, imgs);
  }
  catch(const cv::Exception &e)
  {
    return fail(1, std::string("merge failed: ") + e.what());
  }
  return fail(1, "mode must be hdr or pano");
}

#ifdef _WIN32
// the build uses -municode, so Windows starts the program here with UTF-16 arguments
int wmain(int argc, wchar_t **wargv)
{
  std::vector<std::string> args;
  for(int i = 0; i < argc; i++)
  {
    const int n = WideCharToMultiByte(CP_UTF8, 0, wargv[i], -1, nullptr, 0, nullptr, nullptr);
    std::string u(n > 0 ? n : 1, '\0');
    if(n > 0) WideCharToMultiByte(CP_UTF8, 0, wargv[i], -1, &u[0], n, nullptr, nullptr);
    u.resize(strlen(u.c_str()));
    args.push_back(u);
  }
  std::vector<char *> argv;
  for(auto &a : args) argv.push_back(&a[0]);
  argv.push_back(nullptr);
  return run(argc, argv.data());
}
#else
int main(int argc, char **argv)
{
  return run(argc, argv);
}
#endif
