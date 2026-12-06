import LighthouseCore
import MapKit
import SwiftUI

/// The photos that have a position, as pins on Apple Maps. Select photos in the library, press Place, and click
/// the map where they were taken; a pin selects its photo.
struct MapSheet: View {
    @Environment(LibraryModel.self) private var library
    @State private var pins: [Location] = []
    @State private var camera: MapCameraPosition = .automatic
    @State private var placing = false
    @State private var status = ""
    let onClose: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Button("Place Selected Photos…") {
                    if library.selectedPhotos.isEmpty { status = "Select the photos to place first" }
                    else { placing = true; status = "Click the map where the selected photos were taken" }
                }
                Button("Remove Position") { Task { await set(clear: true) } }
                    .disabled(library.selectedPhotos.isEmpty)
                Spacer()
                Text(status).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                Button("Done", action: onClose).keyboardShortcut(.cancelAction)
            }.padding(8)
            MapReader { proxy in
                Map(position: $camera) {
                    ForEach(pins) { p in
                        Marker(p.name, coordinate: CLLocationCoordinate2D(latitude: p.latitude, longitude: p.longitude))
                            .tint(library.selection.contains(p.id) ? .blue : .red)
                    }
                }
                .onTapGesture(coordinateSpace: .local) { point in
                    guard placing, let c = proxy.convert(point, from: .local) else { return }
                    placing = false
                    Task { await set(latitude: c.latitude, longitude: c.longitude) }
                }
                .accessibilityLabel("Map of photo locations")
            }
        }
        .frame(minWidth: 800, minHeight: 560)
        .task { await reload() }
    }

    private func reload() async {
        guard let engine = library.engine, let r = try? await engine.call("list_locations"), !r.isError else { return }
        pins = Location.parse(r.text)
        status = pins.isEmpty ? "No photo has a position yet. Select some, press Place, and click the map."
                              : "\(pins.count) photo\(pins.count == 1 ? "" : "s") with a position"
        if !pins.isEmpty {
            let lats = pins.map(\.latitude), lons = pins.map(\.longitude)
            let span = MKCoordinateSpan(latitudeDelta: max((lats.max()! - lats.min()!) * 1.4, 0.02),
                                        longitudeDelta: max((lons.max()! - lons.min()!) * 1.4, 0.02))
            camera = .region(MKCoordinateRegion(center: CLLocationCoordinate2D(latitude: (lats.max()! + lats.min()!) / 2,
                                                                               longitude: (lons.max()! + lons.min()!) / 2),
                                                span: span))
        }
    }

    private func set(latitude: Double = 0, longitude: Double = 0, clear: Bool = false) async {
        guard let engine = library.engine else { return }
        let ids = library.selectedPhotos.map(\.id)
        var args: [String: Any] = ["imgids": ids]
        if clear { args["clear"] = true } else { args["latitude"] = latitude; args["longitude"] = longitude }
        _ = try? await engine.call("set_location", args)
        await reload()
    }
}
