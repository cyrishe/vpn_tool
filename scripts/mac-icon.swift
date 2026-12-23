// Render the existing web mark into the resolutions required by an app bundle.
import AppKit

let folder = URL(fileURLWithPath: CommandLine.arguments[1])
let mark = try String(contentsOfFile: "service/control_plane/web/mark.svg", encoding: .utf8)
for side in [16, 32, 128, 256, 512] {
    for scale in 1...2 {
        let pixels = side * scale
        let svg = mark.replacingOccurrences(of: "width=\"36\" height=\"36\" viewBox",
                                             with: "width=\"\(pixels)\" height=\"\(pixels)\" viewBox")
        guard let image = NSImage(data: Data(svg.utf8)),
              let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
                    bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                    colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0) else { fatalError("Invalid icon") }
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: bitmap)
        let rect = CGRect(x: 0, y: 0, width: pixels, height: pixels)
        let margin = CGFloat(pixels) * 0.09
        image.draw(in: rect.insetBy(dx: margin, dy: margin))
        NSGraphicsContext.restoreGraphicsState()
        let name = "icon_\(side)x\(side)" + (scale == 2 ? "@2x" : "") + ".png"
        try bitmap.representation(using: .png, properties: [:])!.write(to: folder.appendingPathComponent(name))
    }
}
