// Nepali text as a picture: Blender does not join Devanagari letters, macOS does.
// swift lettering.swift out.png "text" size y bold     y 0-1: on a clear 1280x720 frame, that far down. y -1: cropped to the words
import AppKit
let a = CommandLine.arguments
let size = CGFloat(Double(a[3])!), y = CGFloat(Double(a[4])!), bold = a[5] == "1"
let font = NSFont(name: bold ? "KohinoorDevanagari-Semibold" : "KohinoorDevanagari-Medium", size: size)!
let p = NSMutableParagraphStyle(); p.alignment = .center
let shade = NSShadow(); shade.shadowColor = NSColor.black.withAlphaComponent(0.85); shade.shadowBlurRadius = size * 0.25; shade.shadowOffset = .zero
var look: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: NSColor(red: 1, green: 0.95, blue: 0.84, alpha: 1), .paragraphStyle: p]
if y >= 0 { look[.shadow] = shade }
let s = NSAttributedString(string: a[2], attributes: look)
let box = s.size()
let w = y < 0 ? Int(ceil(box.width + 20)) : 1280, h = y < 0 ? Int(ceil(box.height)) : 720
let r = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: w, pixelsHigh: h, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: r)
for _ in 0..<(y < 0 ? 1 : 2) { s.draw(at: NSPoint(x: (CGFloat(w) - box.width) / 2, y: y < 0 ? 0 : CGFloat(h) * (1 - y) - box.height / 2)) }
NSGraphicsContext.current!.flushGraphics()
try! r.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: a[1]))
