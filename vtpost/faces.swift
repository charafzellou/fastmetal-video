// Copyright (C) 2027 Charaf Zellou
// SPDX-License-Identifier: AGPL-3.0-or-later
// Apple Vision face detection: faces IMAGE
// Prints one "x0,y0,x1,y1" line per face, largest first, as fractions of the upright image (origin top left).
import Foundation
import ImageIO
import Vision

func fail(_ message: String) -> Never {
  FileHandle.standardError.write(Data("faces error: \(message)\n".utf8))
  exit(1)
}

guard CommandLine.arguments.count == 2 else { fail("usage: faces IMAGE") }
let url = URL(fileURLWithPath: CommandLine.arguments[1])
guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
  let image = CGImageSourceCreateImageAtIndex(source, 0, nil)
else { fail("cannot read \(url.path)") }
let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any]
let raw = (properties?[kCGImagePropertyOrientation] as? NSNumber)?.uint32Value ?? 1
let request = VNDetectFaceRectanglesRequest()
do {
  try VNImageRequestHandler(cgImage: image, orientation: CGImagePropertyOrientation(rawValue: raw) ?? .up)
    .perform([request])
} catch { fail("\(error)") }
let boxes = (request.results ?? []).map(\.boundingBox).sorted { $0.width * $0.height > $1.width * $1.height }
for b in boxes {
  print([b.minX, 1 - b.maxY, b.maxX, 1 - b.minY].map { String(format: "%.4f", $0) }.joined(separator: ","))
}
