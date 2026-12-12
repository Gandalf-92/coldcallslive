// pdftext: prints the text of a PDF. Used by the setup screen when a caller uploads a document.
//   swiftc -O pdftext.swift -o pdftext        (app/bauen.sh and start.sh do this)
//   ./pdftext datei.pdf
import Foundation
import PDFKit

guard CommandLine.arguments.count == 2,
      let doc = PDFDocument(url: URL(fileURLWithPath: CommandLine.arguments[1])) else {
    FileHandle.standardError.write("usage: pdftext datei.pdf\n".data(using: .utf8)!)
    exit(2)
}
var seiten: [String] = []
for i in 0..<doc.pageCount {
    if let s = doc.page(at: i)?.string, !s.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
        seiten.append(s)
    }
}
print(seiten.joined(separator: "\n\n"))
