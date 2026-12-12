// Anrufe.app: Mac window for Anrufe.
// Starts the local server (server.py), shows /schreibtisch in a WebView,
// holds the microphone permission (for ./hoeren, which runs as a child process) and shows
// the QR code for the phone. Build: ./bauen.sh  (swiftc, no Xcode project needed)
//
// Live help: a narrow panel at the right screen edge shows /leiste and stays above other apps
// (the phone app keeps the focus). Global keys, working from any app:
//   ⌃⌥A  answer to what the prospect just said      ⌃⌥D  next script line
//   ⌃⌥X  hide the answer                            ⌃⌥S  previous script line
// The app also holds the "System Audio Recording" permission for ./hoeren --quelle system.

import SwiftUI
import WebKit
import AVFoundation
import CoreImage
import CoreImage.CIFilterBuiltins
import Carbon.HIToolbox

// Repo folder: bauen.sh writes it as "AnrufeOrdner" into the bundle's Info.plist at build time
let ANRUFE_ORDNER = Bundle.main.object(forInfoDictionaryKey: "AnrufeOrdner") as? String ?? ""
let PORT: Int = {
    for f in ["einstellungen.json", "einstellungen.beispiel.json"] {
        if let d = FileManager.default.contents(atPath: ANRUFE_ORDNER + "/" + f),
           let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any], let p = j["port"] as? Int {
            return p
        }
    }
    return 8791
}()
let BASIS = "http://127.0.0.1:\(PORT)"

// ------------------------------------------------------------------ Model
final class Modell: ObservableObject {
    @Published var bereit = false
    @Published var fehler: String? = nil
    @Published var mikro = "asking"
    @Published var seite = "schreibtisch"   // schreibtisch | auswertung
    @Published var urlHandy = ""
    @Published var neuladen = 0
    private var server: Process? = nil
    private var eigener = false
    private var versuche = 0

    func start() {
        AVCaptureDevice.requestAccess(for: .audio) { ok in
            DispatchQueue.main.async { self.mikro = ok ? "allowed" : "denied" }
        }
        gesund { laeuft in
            if laeuft { self.fertig() } else { self.starteServer() }
        }
    }

    private func gesund(_ cb: @escaping (Bool) -> Void) {
        var req = URLRequest(url: URL(string: BASIS + "/gesund")!)
        req.timeoutInterval = 1.5
        URLSession.shared.dataTask(with: req) { d, r, _ in
            let ok = (r as? HTTPURLResponse)?.statusCode == 200 && d != nil
            DispatchQueue.main.async { cb(ok) }
        }.resume()
    }

    private func starteServer() {
        let fm = FileManager.default
        guard fm.fileExists(atPath: ANRUFE_ORDNER + "/server.py") else {
            fehler = "Folder not found:\n\(ANRUFE_ORDNER)\nIf you moved the folder, run app/bauen.sh again."
            return
        }
        let py = fm.fileExists(atPath: "/opt/homebrew/bin/python3") ? "/opt/homebrew/bin/python3" : "/usr/bin/python3"
        let p = Process()
        p.executableURL = URL(fileURLWithPath: py)
        p.arguments = [ANRUFE_ORDNER + "/server.py", "--port", "\(PORT)"]
        p.currentDirectoryURL = URL(fileURLWithPath: ANRUFE_ORDNER)
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + NSString(string: "~/.local/bin").expandingTildeInPath + ":/usr/bin:/bin:/usr/sbin:/sbin"
        env["PYTHONUNBUFFERED"] = "1"
        p.environment = env
        try? fm.createDirectory(atPath: ANRUFE_ORDNER + "/daten", withIntermediateDirectories: true)
        let log = ANRUFE_ORDNER + "/daten/anrufe-app.log"
        if !fm.fileExists(atPath: log) { fm.createFile(atPath: log, contents: nil) }
        if let h = FileHandle(forWritingAtPath: log) {
            h.seekToEndOfFile()
            p.standardOutput = h
            p.standardError = h
        }
        do {
            try p.run()
        } catch {
            fehler = "Server does not start: \(error.localizedDescription)"
            return
        }
        server = p
        eigener = true
        warte()
    }

    private func warte() {
        versuche += 1
        gesund { ok in
            if ok { self.fertig(); return }
            if let s = self.server, !s.isRunning {
                self.fehler = "Server quit right away. See daten/anrufe-app.log"
                return
            }
            if self.versuche > 240 { self.fehler = "Server does not answer on port \(PORT).\nIf macOS asked for access to the folder or the microphone: allow it and restart Anrufe."; return }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.warte() }
        }
    }

    private func fertig() {
        bereit = true
        Leiste.shared.zeigen()
        var req = URLRequest(url: URL(string: BASIS + "/api/zustand")!)
        req.timeoutInterval = 3
        URLSession.shared.dataTask(with: req) { d, _, _ in
            guard let d = d, let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
                  let u = j["url_handy"] as? String else { return }
            DispatchQueue.main.async { self.urlHandy = u }
        }.resume()
    }

    func stop() {
        if eigener, let s = server, s.isRunning { s.terminate() }
    }

    func qr(_ text: String, groesse: CGFloat = 220) -> NSImage? {
        let f = CIFilter.qrCodeGenerator()
        f.message = Data(text.utf8)
        f.correctionLevel = "M"
        guard let img = f.outputImage else { return nil }
        let s = groesse / img.extent.width
        let out = img.transformed(by: CGAffineTransform(scaleX: s, y: s))
        let rep = NSCIImageRep(ciImage: out)
        let n = NSImage(size: rep.size)
        n.addRepresentation(rep)
        return n
    }
}

// ------------------------------------------------------------------ Side tab (floating panel)
final class Leiste: NSObject, WKNavigationDelegate, WKUIDelegate {
    static let shared = Leiste()
    private var panel: NSPanel? = nil
    private var web: WKWebView? = nil

    func zeigen() {
        if let p = panel { p.orderFrontRegardless(); return }
        let s = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let b: CGFloat = 360, h = min(s.height - 24, 860)
        let p = NSPanel(contentRect: NSRect(x: s.maxX - b - 10, y: s.maxY - h - 10, width: b, height: h),
                        styleMask: [.titled, .closable, .resizable, .nonactivatingPanel, .utilityWindow],
                        backing: .buffered, defer: false)
        p.title = "Anrufe"
        p.level = .floating                      // above the phone app and the browser
        p.isFloatingPanel = true
        p.hidesOnDeactivate = false              // stays visible while another app is in front
        p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        p.isReleasedWhenClosed = false
        p.minSize = NSSize(width: 300, height: 320)
        let w = WKWebView(frame: .zero, configuration: WKWebViewConfiguration())
        w.navigationDelegate = self
        w.uiDelegate = self
        w.load(URLRequest(url: URL(string: BASIS + "/leiste")!))
        p.contentView = w
        p.setFrameAutosaveName("AnrufeLeiste")   // remembers where you put it
        p.orderFrontRegardless()
        panel = p
        web = w
    }

    func umschalten() {
        if let p = panel, p.isVisible { p.orderOut(nil) } else { zeigen() }
    }

    func neuLaden() { web?.reload() }

    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if let u = a.request.url, let h = u.host, h != "127.0.0.1", h != "localhost" {
            NSWorkspace.shared.open(u)
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    // confirm() in the page ("Anruf abbrechen?"): without this a WKWebView always answers no
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        completionHandler(jaNein(message))
    }
    func webView(_ w: WKWebView, runOpenPanelWith p: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        dateienWaehlen(p, completionHandler)
    }
}

func jaNein(_ frage: String) -> Bool {
    let a = NSAlert()
    a.messageText = frage
    a.addButton(withTitle: "Ja")
    a.addButton(withTitle: "Nein")
    return a.runModal() == .alertFirstButtonReturn
}

func dateienWaehlen(_ p: WKOpenPanelParameters, _ fertig: @escaping ([URL]?) -> Void) {
    let o = NSOpenPanel()
    o.allowsMultipleSelection = p.allowsMultipleSelection
    o.canChooseDirectories = false
    o.canChooseFiles = true
    NSApp.activate(ignoringOtherApps: true)
    o.begin { fertig($0 == .OK ? o.urls : nil) }
}

// ------------------------------------------------------------------ Global keys
enum Tasten {
    static let aktionen: [(Int, String, String)] = [
        (kVK_ANSI_A, "vorschlag", "{}"),
        (kVK_ANSI_D, "schritt", "{\"richtung\":1}"),
        (kVK_ANSI_S, "schritt", "{\"richtung\":-1}"),
        (kVK_ANSI_X, "vorschlag_weg", "{}"),
    ]
    static var refs: [EventHotKeyRef?] = []

    static func anmelden() {
        var spec = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, ev, _ in
            var id = EventHotKeyID()
            GetEventParameter(ev, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID), nil,
                              MemoryLayout<EventHotKeyID>.size, nil, &id)
            Tasten.ausloesen(Int(id.id))
            return noErr
        }, 1, &spec, nil, nil)
        for (i, a) in aktionen.enumerated() {
            var ref: EventHotKeyRef? = nil
            let st = RegisterEventHotKey(UInt32(a.0), UInt32(controlKey | optionKey),
                                         EventHotKeyID(signature: OSType(0x414E5246), id: UInt32(i)),
                                         GetApplicationEventTarget(), 0, &ref)
            if st != noErr { NSLog("Anrufe: key %d is taken by another app (%d)", i, st) }
            refs.append(ref)
        }
    }

    static func ausloesen(_ i: Int) {
        guard i >= 0, i < aktionen.count else { return }
        let a = aktionen[i]
        var req = URLRequest(url: URL(string: BASIS + "/api/" + a.1)!)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = a.2.data(using: .utf8)
        req.timeoutInterval = 5
        URLSession.shared.dataTask(with: req).resume()
        DispatchQueue.main.async { Leiste.shared.zeigen() }
    }
}

// ------------------------------------------------------------------ WebView
struct Web: NSViewRepresentable {
    @EnvironmentObject var m: Modell
    func makeCoordinator() -> Koord { Koord() }
    func makeNSView(context: Context) -> WKWebView {
        let cfg = WKWebViewConfiguration()
        cfg.preferences.setValue(true, forKey: "developerExtrasEnabled")
        let w = WKWebView(frame: .zero, configuration: cfg)
        w.navigationDelegate = context.coordinator
        w.uiDelegate = context.coordinator
        w.setValue(false, forKey: "drawsBackground")
        w.load(URLRequest(url: URL(string: BASIS + "/" + m.seite)!))
        context.coordinator.seite = m.seite
        context.coordinator.neuladen = m.neuladen
        return w
    }
    func updateNSView(_ w: WKWebView, context: Context) {
        if context.coordinator.seite != m.seite {
            context.coordinator.seite = m.seite
            w.load(URLRequest(url: URL(string: BASIS + "/" + m.seite)!))
        } else if context.coordinator.neuladen != m.neuladen {
            context.coordinator.neuladen = m.neuladen
            w.reload()
        }
    }
    final class Koord: NSObject, WKNavigationDelegate, WKUIDelegate {
        var seite = ""
        var neuladen = 0
        // "Dateien hinzufügen" in the setup screen: a WKWebView shows no file dialog by itself
        func webView(_ w: WKWebView, runOpenPanelWith p: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
            dateienWaehlen(p, completionHandler)
        }
        func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
            completionHandler(jaNein(message))
        }
        func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            if let u = a.request.url, let h = u.host, h != "127.0.0.1", h != "localhost" {
                NSWorkspace.shared.open(u)   // outside links (the business website) open in the browser
                decisionHandler(.cancel)
                return
            }
            decisionHandler(.allow)
        }
    }
}

// ------------------------------------------------------------------ Views
struct Inhalt: View {
    @EnvironmentObject var m: Modell
    @State private var zeigeQR = false

    var body: some View {
        ZStack {
            Color(red: 0.969, green: 0.957, blue: 0.925).ignoresSafeArea()
            if let f = m.fehler {
                VStack(spacing: 12) {
                    Image(systemName: "exclamationmark.triangle.fill").font(.system(size: 40)).foregroundStyle(.yellow)
                    Text("Anrufe cannot start").font(.title2.bold())
                    Text(f).multilineTextAlignment(.center).foregroundStyle(.secondary)
                }.padding(40)
            } else if m.bereit {
                Web().ignoresSafeArea()
            } else {
                VStack(spacing: 14) {
                    ProgressView().controlSize(.large)
                    Text("Starting server …").foregroundStyle(.secondary)
                    Text("If macOS asks for access to the folder or the microphone: allow it. This only happens the first time.").font(.caption).foregroundStyle(.tertiary).multilineTextAlignment(.center).frame(maxWidth: 360)
                }
            }
        }
        .toolbar {
            ToolbarItemGroup(placement: .navigation) {
                Picker("", selection: $m.seite) {
                    Text("Desk").tag("schreibtisch")
                    Text("Stats").tag("auswertung")
                    Text("Einrichten").tag("einrichten")
                }.pickerStyle(.segmented).frame(width: 320)
            }
            ToolbarItemGroup(placement: .primaryAction) {
                HStack(spacing: 6) {
                    Circle().fill(m.bereit ? Color.green : Color.gray).frame(width: 8, height: 8)
                    Text(m.bereit ? "Server running" : "starting").font(.caption).foregroundStyle(.secondary)
                    Circle().fill(m.mikro == "allowed" ? Color.green : (m.mikro == "denied" ? Color.red : Color.gray)).frame(width: 8, height: 8).padding(.leading, 8)
                    Text("Mic " + m.mikro).font(.caption).foregroundStyle(.secondary)
                }
                Button { Leiste.shared.umschalten() } label: { Label("Leiste", systemImage: "sidebar.right") }
                    .help("Seitenleiste für den Anruf ein- oder ausblenden")
                Button { m.neuladen += 1; Leiste.shared.neuLaden() } label: { Label("Reload", systemImage: "arrow.clockwise") }
                Button { zeigeQR.toggle() } label: { Label("Phone", systemImage: "iphone") }
                    .popover(isPresented: $zeigeQR, arrowEdge: .bottom) {
                        VStack(spacing: 10) {
                            Text("Open on your phone").font(.headline)
                            if !m.urlHandy.isEmpty, let img = m.qr(m.urlHandy) {
                                Image(nsImage: img).interpolation(.none).resizable().frame(width: 220, height: 220)
                                    .background(Color.white).cornerRadius(8)
                            }
                            Text(m.urlHandy.isEmpty ? "Loading address …" : m.urlHandy).font(.system(.body, design: .monospaced)).textSelection(.enabled)
                            Text("Same Wi-Fi. Open in Safari, then “Add to Home Screen”.").font(.caption).foregroundStyle(.secondary).multilineTextAlignment(.center)
                            Button("Copy address") {
                                NSPasteboard.general.clearContents()
                                NSPasteboard.general.setString(m.urlHandy, forType: .string)
                            }
                        }.padding(18).frame(width: 300)
                    }
            }
        }
        .navigationTitle("Anrufe")
        .frame(minWidth: 900, minHeight: 600)
        .onAppear { m.start() }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    var m: Modell? = nil
    // the big window may be closed during calls; the side tab keeps running. Quit with ⌘Q.
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
    func applicationDidFinishLaunching(_ notification: Notification) { Tasten.anmelden() }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        Leiste.shared.zeigen()
        return true
    }
    func applicationWillTerminate(_ notification: Notification) { m?.stop() }
}

@main
struct AnrufeApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var delegate
    @StateObject private var m = Modell()
    var body: some Scene {
        WindowGroup("Anrufe") {
            Inhalt().environmentObject(m).onAppear { delegate.m = m }
        }
        .windowToolbarStyle(.unified)
        .defaultSize(width: 1320, height: 900)
        .commands { CommandGroup(replacing: .newItem) { } }
    }
}
