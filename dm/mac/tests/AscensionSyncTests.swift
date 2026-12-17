// swiftc -parse-as-library dm/mac/SaveSyncReport.swift dm/mac/tests/AscensionSyncTests.swift -o /tmp/sync-tests
import Foundation

@main
struct AscensionSyncTests {
    static func main() {
        func report(_ extra: String = "") -> SaveSyncReport {
            SaveSyncReport(line: "sync=1 conflict=0 cloud=1 local=a chash=a sametitle=1 " + extra)!
        }
        func status(_ value: String = "", current: Bool = true, failed: Bool = false,
                    conflict: Bool = false) -> AscensionSyncStatus {
            AscensionSyncStatus.resolve(report(value), current: current, failed: failed, fileConflict: conflict)
        }
        precondition(status() == .synced)
        precondition(status(current: false) == .pending)
        precondition(status(failed: true) == .unavailable)
        precondition(status(conflict: true) == .driveConflict)
        precondition(status("cloud=0 chash=- local=-") == .ready)
        precondition(status("cloud=0 chash=-") == .local)
        precondition(status("sync=0") == .unavailable)
        precondition(status("chash=-") == .unavailable)
        precondition(status("sametitle=0") == .unavailable)
        precondition(status("cloud=-1") == .unavailable)
        precondition(status("local=b") == .different)
        precondition(status("local=b conflict=1") == .conflict)
        precondition(SaveSyncReport.step(report()) == .play("ask"))
        precondition(SaveSyncReport.step(report("cloud=-1")) == .unreadable)
        let split = report("conflict=1 chash=b")
        precondition(SaveSyncReport.step(split) == .choose)
        precondition(split.localChoice == "local:b" && split.cloudChoice == "cloud:b")
        print("16 launcher save status and conflict checks passed")
    }
}
