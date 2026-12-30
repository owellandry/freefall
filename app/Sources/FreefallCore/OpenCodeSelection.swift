import Darwin
import Foundation

/// OpenCode V2 is a relay, not a model company or evidence of offline inference.
/// No operator override in the desktop client can qualify a user-data route.
public enum OpenCodeSelection {
    public static let providerName = "OpenCode"
    public static let defaultEndpoint = "http://127.0.0.1:4096"
    public static let blocked = "OpenCode 2.7.0 is diagnostic only. The upstream destination and desktop safety capabilities have not been verified. No desktop task, capture or Drive is available."
    public static let unknownProvider = "Provider unavailable in this version. Choose a supported provider in Settings > Models."
    public static let fixtureCommand = "freefall doctor --opencode-fixture opencode:fixture/demo-vision"

    /// Preserve opaque, case-sensitive model paths. Never trim or resolve a default.
    public static func validPair(_ pair: String) -> Bool {
        let parts = pair.split(separator: "/", omittingEmptySubsequences: false)
        guard ("opencode:" + pair).utf8.count <= 256, parts.count >= 2,
              !parts.contains(where: { $0.isEmpty }) else { return false }
        return !pair.unicodeScalars.contains { scalar in
            scalar == "#" || scalar.properties.isWhitespace ||
                [.control, .format, .surrogate, .privateUse, .unassigned].contains(scalar.properties.generalCategory)
        }
    }

    /// Display only a validated, numeric loopback origin. Never echo rejected
    /// input (it may contain a password, path or query). This is not a trust grant.
    public static func endpoint(_ raw: String?) -> String? {
        let value = raw ?? defaultEndpoint
        guard value.utf8.count <= 128,
              let match = value.range(of: #"^https?://(?:127(?:\.(?:0|[1-9][0-9]{0,2})){3}|\[[0-9a-fA-F:]+\])(?::[0-9]{1,5})?/?$"#, options: [.regularExpression, .caseInsensitive]),
              match == (value.startIndex..<value.endIndex), let c = URLComponents(string: value),
              let rawHost = c.host, let scheme = c.scheme?.lowercased() else { return nil }
        let host = rawHost.trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
        var ip6 = in6_addr()
        let numeric: String
        if host.contains(":") {
            guard inet_pton(AF_INET6, host, &ip6) == 1 else { return nil }
            let loopback = withUnsafeBytes(of: &ip6) { bytes in
                bytes.last == 1 && bytes.dropLast().allSatisfy { $0 == 0 }
            }
            guard loopback else { return nil }
            numeric = "[::1]"
        } else {
            guard host.split(separator: ".").allSatisfy({ UInt8($0) != nil }) else { return nil }
            numeric = host
        }
        let standard = scheme == "https" ? 443 : 80
        let port = c.port ?? standard
        guard (1...65535).contains(port) else { return nil }
        return scheme + "://" + numeric + (port == standard ? "" : ":" + String(port))
    }

    /// Text used before and after a handshake, including app notes. A pair
    /// identifies the requested model, not the company actually receiving data.
    public static func route(_ pair: String?) -> String {
        if let pair, validPair(pair) { return "OpenCode (\(pair); upstream unverified)" }
        return "OpenCode (no verified model or upstream)"
    }

    /// Includes nested planner/checker wrappers. A loopback brain, a valid
    /// owner proof, and screen_local=true do not qualify an OpenCode route.
    public static func reportProblem(_ created: SessionCreated) -> String? {
        if reported(by: created) { return blocked }
        // The wire accepts exactly two nonempty decider halves, not a chain.
        if let decider = created.decider?.trimmingCharacters(in: .whitespacesAndNewlines),
           decider.lowercased().hasPrefix("split:") {
            let halves = Disclosure.halves(decider)
            if halves.count != 2 || halves.contains(where: { $0.isEmpty || $0.lowercased().hasPrefix("split:") }) {
                return "The brain reported an invalid safety-check route. Desktop sharing is blocked."
            }
        }
        return nil
    }

    public static func reported(by created: SessionCreated) -> Bool {
        [created.provider, created.decider, created.stt].compactMap { $0 }.contains { reported(spec: $0) }
    }

    public static func reported(spec: String, depth: Int = 0) -> Bool {
        guard depth < 8 else { return true }  // never descend into unbounded wrappers
        let pair = spec.trimmingCharacters(in: .whitespacesAndNewlines)
            .split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false)
        guard let first = pair.first else { return false }
        switch first.trimmingCharacters(in: .whitespaces).lowercased() {
        case "opencode": return true
        case "structured": return pair.count == 2 && reported(spec: String(pair[1]), depth: depth + 1)
        case "split":
            return pair.count == 2 && pair[1].split(separator: "|").contains { reported(spec: String($0), depth: depth + 1) }
        default: return false
        }
    }
}
