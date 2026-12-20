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

extension View {
    /// For the messages that pop up at the bottom: nearly opaque, with an edge and a shadow, so the words stay readable
    /// over any photo (clear Liquid Glass lets a busy picture show through the text).
    func lighthouseToast(cornerRadius: CGFloat = 20) -> some View {
        self.foregroundStyle(.primary)
            .background(RoundedRectangle(cornerRadius: cornerRadius).fill(Color(nsColor: .windowBackgroundColor).opacity(0.96)))
            .overlay(RoundedRectangle(cornerRadius: cornerRadius).strokeBorder(.primary.opacity(0.18), lineWidth: 1))
            .shadow(color: .black.opacity(0.3), radius: 14, y: 4)
    }
}
