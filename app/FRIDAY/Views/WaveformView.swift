import SwiftUI

/// Bars driven by a real level. With no level, bars stay flat: no fake waveform.
struct WaveformView: View {
    /// Real input level 0...1, or nil when there is no audio source.
    var level: Double?
    var barCount: Int = 11

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 30.0, paused: level == nil)) { timeline in
            let t = timeline.date.timeIntervalSinceReferenceDate
            HStack(spacing: 3) {
                ForEach(0..<barCount, id: \.self) { index in
                    Capsule()
                        .fill(Color.accentColor.opacity(level == nil ? 0.25 : 0.85))
                        .frame(width: 3, height: barHeight(index: index, time: t))
                }
            }
            .frame(height: 36)
            .animation(.easeOut(duration: 0.12), value: level)
        }
        .accessibilityHidden(true)
    }

    private func barHeight(index: Int, time: TimeInterval) -> CGFloat {
        guard let level else { return 4 }
        let phase = Double(index) * 0.7 + time * 6
        let wave = (sin(phase) + 1) / 2
        let clamped = min(max(level, 0), 1)
        return CGFloat(4 + 30 * clamped * (0.35 + 0.65 * wave))
    }
}
