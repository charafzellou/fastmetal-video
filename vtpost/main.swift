// Copyright (C) 2027 Charaf Zellou
// SPDX-License-Identifier: AGPL-3.0-or-later
// Apple VideoToolbox export: raw BGRA frames on stdin -> mp4, one frame at a time.
//   vtpost WIDTH HEIGHT FPS SCALE(1|1.5|2) OUT_WIDTH OUT_HEIGHT OUTPUT.mp4 [MBPS]
// SCALE is Apple's ML super resolution; the result is then resampled to OUT_WIDTH x OUT_HEIGHT.
// Timings go to stderr.
import AVFoundation
import CoreVideo
import Foundation
import VideoToolbox

struct Failure: Error, CustomStringConvertible { let description: String }
func check(_ status: OSStatus, _ what: String) throws {
  if status != noErr { throw Failure(description: "\(what) failed: \(status)") }
}

func makePool(_ width: Int, _ height: Int, _ attributes: [String: Any]) throws -> CVPixelBufferPool {
  var merged = attributes
  merged[kCVPixelBufferWidthKey as String] = width
  merged[kCVPixelBufferHeightKey as String] = height
  merged[kCVPixelBufferIOSurfacePropertiesKey as String] = [String: Any]()
  merged[kCVPixelBufferMetalCompatibilityKey as String] = true
  if let formats = merged[kCVPixelBufferPixelFormatTypeKey as String] as? [Any], let first = formats.first {
    merged[kCVPixelBufferPixelFormatTypeKey as String] = first
  }
  var pool: CVPixelBufferPool?
  try check(CVPixelBufferPoolCreate(nil, nil, merged as CFDictionary, &pool), "pool")
  return pool!
}

func buffer(_ pool: CVPixelBufferPool) throws -> CVPixelBuffer {
  var out: CVPixelBuffer?
  try check(CVPixelBufferPoolCreatePixelBuffer(nil, pool, &out), "pixel buffer")
  let b = out!
  CVBufferSetAttachment(b, kCVImageBufferColorPrimariesKey, kCVImageBufferColorPrimaries_ITU_R_709_2, .shouldPropagate)
  CVBufferSetAttachment(b, kCVImageBufferTransferFunctionKey, kCVImageBufferTransferFunction_ITU_R_709_2, .shouldPropagate)
  CVBufferSetAttachment(b, kCVImageBufferYCbCrMatrixKey, kCVImageBufferYCbCrMatrix_ITU_R_709_2, .shouldPropagate)
  return b
}

final class Converter {
  let session: VTPixelTransferSession
  let pool: CVPixelBufferPool
  init(_ pool: CVPixelBufferPool) throws {
    var s: VTPixelTransferSession?
    try check(VTPixelTransferSessionCreate(allocator: nil, pixelTransferSessionOut: &s), "transfer session")
    session = s!
    self.pool = pool
    VTSessionSetProperty(session, key: kVTPixelTransferPropertyKey_ScalingMode, value: kVTScalingMode_Normal)
    VTSessionSetProperty(session, key: kVTPixelTransferPropertyKey_DownsamplingMode, value: kVTDownsamplingMode_Average)
  }
  func callAsFunction(_ source: CVPixelBuffer) throws -> CVPixelBuffer {
    let out = try buffer(pool)
    try check(VTPixelTransferSessionTransferImage(session, from: source, to: out), "transfer")
    return out
  }
}

/// False at the end of the input; throws if it ends inside a frame.
func readFrame(_ base: UnsafeMutableRawPointer, _ count: Int) throws -> Bool {
  var done = 0
  while done < count {
    let n = read(0, base + done, count - done)
    if n < 0 && errno == EINTR { continue }
    if n <= 0 {
      if done == 0 && n == 0 { return false }
      throw Failure(description: "input ended inside a frame")
    }
    done += n
  }
  return true
}

func run() async throws {
  let a = CommandLine.arguments
  guard a.count >= 8, let w = Int(a[1]), let h = Int(a[2]), let fps = Int32(a[3]), let scale = Float(a[4]),
    let outW = Int(a[5]), let outH = Int(a[6])
  else { throw Failure(description: "usage: vtpost W H FPS SCALE OUT_W OUT_H OUTPUT.mp4 [MBPS]") }
  let url = URL(fileURLWithPath: a[7])
  let mbps = a.count > 8 ? Double(a[8])! : 16
  let clock = ContinuousClock()
  var tRead = Duration.zero, tScale = Duration.zero, tEncode = Duration.zero

  try? FileManager.default.removeItem(at: url)
  let writer = try AVAssetWriter(outputURL: url, fileType: .mp4)
  let input = AVAssetWriterInput(mediaType: .video, outputSettings: [
    AVVideoCodecKey: AVVideoCodecType.h264, AVVideoWidthKey: outW, AVVideoHeightKey: outH,
    AVVideoColorPropertiesKey: [
      AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2,
      AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_709_2,
      AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2,
    ],
    AVVideoCompressionPropertiesKey: [
      AVVideoAverageBitRateKey: Int(mbps * 1_000_000), AVVideoProfileLevelKey: AVVideoProfileLevelH264HighAutoLevel,
    ],
  ])
  let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: nil)
  writer.add(input)
  guard writer.startWriting() else { throw writer.error ?? Failure(description: "writer") }
  writer.startSession(atSourceTime: .zero)
  let toOutput = try Converter(
    makePool(outW, outH, [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange]))

  var upscale: ((CVPixelBuffer, CMTime) async throws -> CVPixelBuffer)?
  if scale > 1 {
    guard VTLowLatencySuperResolutionScalerConfiguration.supportedScaleFactors(frameWidth: w, frameHeight: h)
      .contains(scale)
    else { throw Failure(description: "super resolution x\(scale) does not support \(w)x\(h)") }
    let config = VTLowLatencySuperResolutionScalerConfiguration(frameWidth: w, frameHeight: h, scaleFactor: scale)
    let toSource = try Converter(makePool(w, h, config.sourcePixelBufferAttributes))
    let destination = try makePool(
      Int((Float(w) * scale).rounded()), Int((Float(h) * scale).rounded()), config.destinationPixelBufferAttributes)
    let processor = VTFrameProcessor()
    try processor.startSession(configuration: config)
    upscale = { source, time in
      let out = try buffer(destination)
      guard let from = VTFrameProcessorFrame(buffer: try toSource(source), presentationTimeStamp: time),
        let to = VTFrameProcessorFrame(buffer: out, presentationTimeStamp: time)
      else { throw Failure(description: "super resolution frame rejected") }
      _ = try await processor.process(
        parameters: VTLowLatencySuperResolutionScalerParameters(sourceFrame: from, destinationFrame: to))
      return out
    }
  }

  let bgra = try makePool(w, h, [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA])
  let packed = UnsafeMutableRawPointer.allocate(byteCount: w * h * 4, alignment: 64)
  defer { packed.deallocate() }
  var count = 0
  while true {
    var t = clock.now
    guard try readFrame(packed, w * h * 4) else { break }
    var frame = try buffer(bgra)
    CVPixelBufferLockBaseAddress(frame, [])
    let dst = CVPixelBufferGetBaseAddress(frame)!
    let stride = CVPixelBufferGetBytesPerRow(frame)
    for y in 0..<h { memcpy(dst + y * stride, packed + y * w * 4, w * 4) }
    CVPixelBufferUnlockBaseAddress(frame, [])
    tRead += clock.now - t
    t = clock.now
    let time = CMTime(value: CMTimeValue(count), timescale: fps)
    if let upscale { frame = try await upscale(frame, time) }
    tScale += clock.now - t
    t = clock.now
    while !input.isReadyForMoreMediaData { usleep(500) }
    if !adaptor.append(try toOutput(frame), withPresentationTime: time) {
      throw writer.error ?? Failure(description: "append")
    }
    tEncode += clock.now - t
    count += 1
  }
  if count == 0 { throw Failure(description: "no frames on stdin") }
  let t = clock.now
  input.markAsFinished()
  await writer.finishWriting()
  if writer.status != .completed { throw writer.error ?? Failure(description: "finish") }
  tEncode += clock.now - t
  let s = { (d: Duration) in String(format: "%.2fs", Double(d.components.seconds) + Double(d.components.attoseconds) / 1e18) }
  FileHandle.standardError.write(Data(
    "vtpost \(count) frames, waiting for input \(s(tRead)), upscale \(s(tScale)), encode \(s(tEncode))\n".utf8))
}

do { try await run() } catch {
  FileHandle.standardError.write(Data("vtpost error: \(error)\n".utf8))
  exit(1)
}
