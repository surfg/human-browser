import AppKit

// Render the same vector geometry as assets/icon.svg, with macOS icon margins.
let image = NSImage(size: NSSize(width: 1024, height: 1024))
image.lockFocus()
NSColor.clear.setFill()
NSRect(x: 0, y: 0, width: 1024, height: 1024).fill()
NSColor(calibratedRed: 23/255, green: 27/255, blue: 25/255, alpha: 1).setFill()
NSBezierPath(roundedRect: NSRect(x: 70, y: 70, width: 884, height: 884), xRadius: 221, yRadius: 221).fill()
let transform = AffineTransform(m11: 10.22125, m12: 0, m21: 0, m22: -10.22125, tX: 103.15, tY: 920.85)
func shape(_ coordinates: (NSBezierPath) -> Void, _ dark: Bool = false) {
    let path = NSBezierPath()
    coordinates(path)
    path.transform(using: transform)
    (dark ? NSColor(calibratedRed: 23/255, green: 27/255, blue: 25/255, alpha: 1)
          : NSColor(calibratedRed: 238/255, green: 242/255, blue: 233/255, alpha: 1)).setFill()
    path.fill()
}
shape { p in
    p.move(to: NSPoint(x: 40, y: 12))
    p.curve(to: NSPoint(x: 15, y: 39), controlPoint1: NSPoint(x: 25, y: 12), controlPoint2: NSPoint(x: 15, y: 23))
    p.line(to: NSPoint(x: 15, y: 48))
    p.curve(to: NSPoint(x: 40, y: 73), controlPoint1: NSPoint(x: 15, y: 61), controlPoint2: NSPoint(x: 26, y: 69))
    p.curve(to: NSPoint(x: 65, y: 48), controlPoint1: NSPoint(x: 54, y: 69), controlPoint2: NSPoint(x: 65, y: 61))
    p.line(to: NSPoint(x: 65, y: 39))
    p.curve(to: NSPoint(x: 40, y: 12), controlPoint1: NSPoint(x: 65, y: 23), controlPoint2: NSPoint(x: 55, y: 12))
    p.close()
}
shape { p in
    p.move(to: NSPoint(x: 16, y: 37));p.line(to: NSPoint(x: 3, y: 30));p.line(to: NSPoint(x: 5, y: 45));p.line(to: NSPoint(x: 16, y: 43));p.line(to: NSPoint(x: 6, y: 55));p.line(to: NSPoint(x: 21, y: 51));p.close()
}
shape({ p in
    p.move(to: NSPoint(x: 20, y: 32));p.curve(to: NSPoint(x: 60, y: 32), controlPoint1: NSPoint(x: 33, y: 27), controlPoint2: NSPoint(x: 47, y: 27));p.line(to: NSPoint(x: 58, y: 47));p.curve(to: NSPoint(x: 22, y: 47), controlPoint1: NSPoint(x: 46, y: 51), controlPoint2: NSPoint(x: 34, y: 51));p.close()
}, true)
shape { p in
    p.move(to: NSPoint(x: 25, y: 36));p.line(to: NSPoint(x: 37, y: 41));p.line(to: NSPoint(x: 26, y: 43));p.close()
    p.move(to: NSPoint(x: 55, y: 36));p.line(to: NSPoint(x: 43, y: 41));p.line(to: NSPoint(x: 54, y: 43));p.close()
}
image.unlockFocus()
let bitmap = NSBitmapImageRep(data: image.tiffRepresentation!)!
try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
