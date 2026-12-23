import SwiftUI

/// The states the orb can show. The app maps real engine and voice state onto these.
/// `listening` and `speaking` are rendered but nothing sets them until the voice engine exists.
enum OrbState: Equatable {
    case off, idle, listening, thinking, speaking, working, paused, completed

    init(phase: TaskStateManager.Phase, enabled: Bool) {
        guard enabled else { self = .off; return }
        switch phase {
        case .off: self = .off
        case .idle, .stopped, .cancelled, .blocked, .failed: self = .idle
        case .thinking: self = .thinking
        case .working: self = .working
        case .paused: self = .paused
        case .completed: self = .completed
        }
    }
}

/// Siri-style orb. Motion is a function of the real state; nothing loops regardless of state.
struct AnimatedOrb: View {
    let state: OrbState
    /// Real input level, 0...1. nil when no audio source is connected, so the orb does not react.
    var level: Double? = nil
    var diameter: CGFloat = 200

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 60.0, paused: state == .off)) { timeline in
            OrbCanvas(state: state, level: level, time: timeline.date.timeIntervalSinceReferenceDate)
        }
        .frame(width: diameter * 1.5, height: diameter * 1.5)
        .scaleEffect(scale)
        .opacity(opacity)
        .animation(.spring(response: 0.55, dampingFraction: 0.82), value: state)
        .accessibilityElement()
        .accessibilityLabel("FRIDAY \(label)")
    }

    private var scale: CGFloat {
        switch state {
        case .off: return 0.86
        case .listening: return 1.08
        case .speaking: return 1.04
        case .completed: return 1.02
        default: return 1.0
        }
    }

    private var opacity: Double {
        state == .off ? 0.35 : 1.0
    }

    private var label: String {
        switch state {
        case .off: return "off"
        case .idle: return "ready"
        case .listening: return "listening"
        case .thinking: return "thinking"
        case .speaking: return "speaking"
        case .working: return "working"
        case .paused: return "paused"
        case .completed: return "done"
        }
    }
}

private struct OrbCanvas: View {
    let state: OrbState
    let level: Double?
    let time: TimeInterval

    var body: some View {
        Canvas { context, size in
            let center = CGPoint(x: size.width / 2, y: size.height / 2)
            let base = min(size.width, size.height) * 0.22
            let breath = breathAmplitude * sin(time * 2 * .pi / breathPeriod)
            let radius = base * (1 + breath)

            // Glow
            var glow = context
            glow.addFilter(.blur(radius: 18))
            glow.fill(
                Path(ellipseIn: CGRect(x: center.x - radius * 1.35, y: center.y - radius * 1.35,
                                       width: radius * 2.7, height: radius * 2.7)),
                with: .color(Color.accentColor.opacity(glowOpacity))
            )

            // Rotating rings, only while thinking or working
            if state == .thinking || state == .working {
                for i in 0..<2 {
                    let start = time * (i == 0 ? 1.1 : -0.7) + Double(i) * 2.1
                    var arc = Path()
                    arc.addArc(center: center, radius: radius * (1.28 + 0.1 * Double(i)),
                               startAngle: .radians(start), endAngle: .radians(start + 1.5),
                               clockwise: false)
                    context.stroke(arc, with: .color(Color.accentColor.opacity(0.45)), lineWidth: 1.5)
                }
            }

            // Core
            let core = Path(ellipseIn: CGRect(x: center.x - radius, y: center.y - radius,
                                              width: radius * 2, height: radius * 2))
            context.fill(core, with: .radialGradient(
                Gradient(colors: [Color.accentColor.opacity(0.95), Color.accentColor.opacity(0.55)]),
                center: center, startRadius: 0, endRadius: radius))
        }
    }

    /// How much the core swells. Driven by the real level when there is one.
    private var breathAmplitude: Double {
        switch state {
        case .off, .paused: return 0
        case .listening, .speaking: return 0.04 + 0.12 * (level ?? 0)
        case .thinking: return 0.03
        case .working: return 0.015
        case .idle, .completed: return 0.025
        }
    }

    private var breathPeriod: Double {
        switch state {
        case .thinking: return 2.2
        case .working: return 1.6
        default: return 4.0
        }
    }

    private var glowOpacity: Double {
        switch state {
        case .off: return 0.05
        case .paused: return 0.15
        case .idle, .completed: return 0.3
        default: return 0.45
        }
    }
}
