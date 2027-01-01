import AppKit

/// A `preview` call's arguments, asking for Display P3 on a screen that shows more colors than sRGB: the picture comes
/// tagged, and macOS converts it to the screen itself.
@MainActor func forScreen(_ args: [String: Any]) -> [String: Any] {
    guard NSScreen.main?.canRepresent(.p3) == true else { return args }
    var with = args
    with["screen"] = "p3"
    return with
}
