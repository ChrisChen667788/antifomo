// Optional local helper. Build once using swiftc; no source document ever touches disk.
// stdin: one authorized PDF. stdout: one rendered page plus its text/OCR geometry.
import Foundation
import Vision
import PDFKit
import AppKit
import Darwin

func stop() -> Never { exit(70) }
var cpu = rlimit(rlim_cur: 10, rlim_max: 10)
var core = rlimit(rlim_cur: 0, rlim_max: 0)
_ = setrlimit(RLIMIT_CPU, &cpu)
_ = setrlimit(RLIMIT_CORE, &core)
let watchdog = DispatchSource.makeTimerSource()
watchdog.schedule(deadline: .now(), repeating: .milliseconds(60))
watchdog.setEventHandler {
    var used = rusage()
    if getrusage(RUSAGE_SELF, &used) == 0 && used.ru_maxrss > 768*1024*1024 { stop() }
}
watchdog.resume()
guard CommandLine.arguments.count == 3,
      let n = Int(CommandLine.arguments[1]), n > 0, n <= 200,
      let data = try? FileHandle.standardInput.readToEnd(),
      data.count <= 5*1024*1024,
      let book = PDFDocument(data: data), !book.isEncrypted, book.pageCount <= 200,
      let page = book.page(at: n - 1), let ref = page.pageRef else { stop() }

let media = ref.getBoxRect(.mediaBox)
let turn = ((ref.rotationAngle % 360) + 360) % 360
guard turn % 90 == 0, media.width > 0, media.height > 0 else { stop() }
let size = turn % 180 == 0 ? media.size : CGSize(width: media.height,height: media.width)
let factor = 1450 / max(size.width,size.height)
let width = (size.width * factor).rounded(), height = (size.height * factor).rounded()
guard width > 1, height > 1,
      let canvas = CGContext(data:nil, width:Int(width),height:Int(height),bitsPerComponent:8,
                             bytesPerRow:0,space:CGColorSpaceCreateDeviceRGB(),
                             bitmapInfo:CGImageAlphaInfo.noneSkipLast.rawValue) else { stop() }
let frame = CGRect(x:0,y:0,width:width,height:height)
let transform = ref.getDrawingTransform(.mediaBox,rect:CGRect(origin:.zero,size:size),rotate:0,preserveAspectRatio:true)
    .concatenating(CGAffineTransform(scaleX:width / size.width,y:height / size.height))
canvas.setFillColor(CGColor(gray:1,alpha:1))
canvas.fill(frame)
canvas.concatenate(transform)
canvas.drawPDFPage(ref)
guard let pageImage = canvas.makeImage(),
      let png = NSBitmapImageRep(cgImage:pageImage).representation(using:.png,properties:[:]),
      png.count < 6000000 else { stop() }

func box(_ rect: CGRect) -> [Double] {
    if rect.isEmpty || rect.isInfinite { return [] }
    let clipped = rect.intersection(frame)
    if clipped.isEmpty || clipped.width * clipped.height < rect.width * rect.height * 0.98 { return [] }
    return [clipped.minX/width,1-clipped.maxY/height,clipped.width/width,clipped.height/height]
}
var lines = [[String:Any]]()
var version = "PDFKit/"
if CommandLine.arguments[2] == "ocr" {
    let request = VNRecognizeTextRequest()
    request.usesLanguageCorrection = false
    #if ACCURATE
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["zh-Hans","en-US"]
    #if CPU_ONLY
    // Avoid Neural Engine graph compilation on cold, heavily loaded hosts.
    request.usesCPUOnly = true
    #endif
    #else
    request.recognitionLevel = .fast
    request.recognitionLanguages = ["en-US"]
    #endif
    do { try VNImageRequestHandler(cgImage:pageImage, options:[:]).perform([request]) }
    catch { stop() }
    for item in request.results ?? [] {
        guard let candidate = item.topCandidates(1).first else { continue }
        let text = candidate.string
        var tokens = [[String:Any]]()
        text.enumerateSubstrings(in:text.startIndex..<text.endIndex,options:.byWords) { word,range,_,_ in
            if let word = word, let location = try? candidate.boundingBox(for: range) {
                let coords = location.boundingBox
                tokens.append(["text":word, "bbox":box(CGRect(x:coords.minX*width,y:coords.minY*height,
                                   width:coords.width*width,height:coords.height*height))])
            }
        }
        let rect = item.boundingBox
        lines.append(["text":text,"confidence":candidate.confidence,"words":tokens,
                      "bbox":box(CGRect(x:rect.minX*width,y:rect.minY*height,
                                      width:rect.width*width,height:rect.height*height))])
    }
    version = "Vision-" + request.recognitionLanguages.joined(separator: "+") + "-r\(request.revision)/"
} else {
    let selection = page.selection(for:media)?.selectionsByLine() ?? []
    for line in selection {
        guard let text = line.string?.trimmingCharacters(in:.whitespacesAndNewlines), !text.isEmpty else {continue}
        var words = [[String:Any]]()
        if line.numberOfTextRanges(on:page) == 1, let raw = line.string {
            let lineRange = line.range(at:0,on:page)
            raw.enumerateSubstrings(in:raw.startIndex..<raw.endIndex,options:.byWords) { word,range,_,_ in
                let local = NSRange(range,in:raw)
                let absolute = NSRange(location:lineRange.location+local.location,length:local.length)
                if let word = word, let fragment = page.selection(for:absolute), fragment.string == word {
                    words.append(["text":word,"bbox":box(fragment.bounds(for:page).applying(transform))])
                }
            }
        }
        lines.append(["text":text,"words":words,"bbox":box(line.bounds(for:page).applying(transform))])
    }
}
let response:[String:Any] = ["physical":n,"rotation":turn,"png":png.base64EncodedString(),"lines":lines,
                              "version":version + ProcessInfo.processInfo.operatingSystemVersionString]
guard lines.count <= 500, let result = try? JSONSerialization.data(withJSONObject:response),
      result.count < 9000000 else { stop() }
FileHandle.standardOutput.write(result)


exit(0)
