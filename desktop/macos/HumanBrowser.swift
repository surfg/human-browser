import AppKit

// The app bundles its own worker; both platforms share the same local GUI.
final class AppDelegate: NSObject, NSApplicationDelegate {
    private var worker: Process?
    private var log: FileHandle?

    func applicationDidFinishLaunching(_ notification: Notification) {
        let process = Process()
        process.executableURL = Bundle.main.bundleURL
            .appendingPathComponent("Contents/Resources/worker/HumanBrowserMCP")
        process.arguments = ["gui"]
        let logs = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("human-browser-community", isDirectory: true)
        do {
            try FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true,
                                                     attributes: [.posixPermissions: 0o700])
            let logFile = logs.appendingPathComponent("onboarding.log")
            if !FileManager.default.fileExists(atPath: logFile.path) {
                FileManager.default.createFile(atPath: logFile.path, contents: nil,
                                               attributes: [.posixPermissions: 0o600])
            }
            let handle = try FileHandle(forWritingTo: logFile)
            try handle.seekToEnd()
            log = handle
            process.standardOutput = handle
            process.standardError = handle
            process.terminationHandler = { [weak self] finished in
                DispatchQueue.main.async {
                    try? self?.log?.close()
                    if finished.terminationStatus != 0 { self?.showFailure() }
                    NSApplication.shared.terminate(nil)
                }
            }
            worker = process
            try process.run()
        } catch {
            showFailure()
            NSApplication.shared.terminate(nil)
        }
    }

    func applicationWillTerminate(_ notification: Notification) {
        if let process = worker, process.isRunning { process.terminate() }
        try? log?.close()
    }

    private func showFailure() {
        NSApplication.shared.activate(ignoringOtherApps: true)
        let alert = NSAlert()
        alert.messageText = "Could not open Human Browser"
        alert.informativeText = "Check the app location and onboarding.log in the Human Browser data folder."
        alert.addButton(withTitle: "Close")
        alert.runModal()
    }
}

@main
struct HumanBrowserApp {
    static func main() {
        let app = NSApplication.shared
        let delegate = AppDelegate()
        app.setActivationPolicy(.regular)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }
}
