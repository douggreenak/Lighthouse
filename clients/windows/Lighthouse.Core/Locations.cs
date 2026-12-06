using System.Globalization;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>A photo with a position, from the engine's list_locations.</summary>
public sealed record Location(int Id, string Name, double Latitude, double Longitude)
{
    /// <summary>The rows of a list_locations answer; rows without a usable position are dropped.</summary>
    public static List<Location> Parse(string? text)
    {
        var rows = new List<Location>();
        if (string.IsNullOrWhiteSpace(text)) return rows;
        JsonNode? node;
        try { node = JsonNode.Parse(text); } catch (JsonException) { return rows; }
        if (node is not JsonArray arr) return rows;
        foreach (var r in arr)
        {
            try
            {
                var la = r?["latitude"]?.GetValue<double>();
                var lo = r?["longitude"]?.GetValue<double>();
                var id = r?["imgid"]?.GetValue<int>();
                if (la is null || lo is null || id is null || !double.IsFinite(la.Value) || !double.IsFinite(lo.Value)
                    || Math.Abs(la.Value) > 90 || Math.Abs(lo.Value) > 180) continue;
                rows.Add(new Location(id.Value, r?["filename"]?.GetValue<string>() ?? "", la.Value, lo.Value));
            }
            catch (Exception e) when (e is InvalidOperationException or FormatException) { }
        }
        return rows;
    }

    /// <summary>The page the map window shows: Leaflet on OpenStreetMap tiles. The window calls setPins(json) and
    /// setPlacing(bool); the page posts {"pin":[ids]} for a click on a pin and {"place":[lat,lon]} for a click while placing.</summary>
    public static string MapHtml() => """
        <!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
        <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
        <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
        <style>html,body,#map{height:100%;margin:0}#map.placing{cursor:crosshair}</style></head>
        <body><div id="map" role="application" aria-label="Map of photo locations"></div><script>
        var map=L.map('map').setView([20,0],2), layer=L.layerGroup().addTo(map), placing=false;
        L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,
          attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}).addTo(map);
        function post(o){ if(window.chrome&&window.chrome.webview) window.chrome.webview.postMessage(JSON.stringify(o)); }
        function setPins(rows){
          layer.clearLayers(); var pts=[];
          rows.forEach(function(r){ pts.push([r.latitude,r.longitude]);
            L.marker([r.latitude,r.longitude],{title:r.filename}).addTo(layer).on('click',function(){ post({pin:[r.imgid]}); }); });
          if(pts.length) map.fitBounds(pts,{padding:[50,50],maxZoom:15});
        }
        function setPlacing(on){ placing=on; document.getElementById('map').classList.toggle('placing',on); }
        map.on('click',function(e){ if(placing){ placing=false; setPlacing(false); post({place:[e.latlng.lat,e.latlng.lng]}); } });
        post({ready:true});
        </script></body></html>
        """;
}
