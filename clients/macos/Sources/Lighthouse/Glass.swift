import SwiftUI

extension View {
    /// Liquid Glass on macOS 26 and later; a system material before that.
    @ViewBuilder
    func lighthouseGlass(cornerRadius: CGFloat = 18) -> some View {
        if #available(macOS 26.0, *) {
            self.glassEffect(.regular, in: .rect(cornerRadius: cornerRadius))
        } else {
            self.background(.regularMaterial, in: RoundedRectangle(cornerRadius: cornerRadius))
        }
    }
}
