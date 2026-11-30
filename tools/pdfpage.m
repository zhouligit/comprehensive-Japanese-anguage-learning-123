#import <Foundation/Foundation.h>
#import <AppKit/AppKit.h>
#import <PDFKit/PDFKit.h>

/* 把 PDF 的一页画成 PNG。页码从 0 开始。
   教材有的页在文件里是横着存的，缩略图会转正。
   单词分册的一页扫描是左右两面拼在一起，裁剪框才是目录上的那一面。
   用法：pdfpage 文件 页码 输出.png [宽度] */
static BOOL writePNG(NSBitmapImageRep *rep, NSString *path) {
    NSData *png = [rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}];
    return png && [png writeToFile:path atomically:YES];
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc < 4) return 1;
        NSString *pdfPath = [NSString stringWithUTF8String:argv[1]];
        NSInteger index = [[NSString stringWithUTF8String:argv[2]] integerValue];
        NSString *outPath = [NSString stringWithUTF8String:argv[3]];
        CGFloat maxWidth = argc >= 5 ? [[NSString stringWithUTF8String:argv[4]] doubleValue] : 1400;
        if (maxWidth < 400) maxWidth = 400;

        PDFDocument *doc = [[PDFDocument alloc] initWithURL:[NSURL fileURLWithPath:pdfPath]];
        if (!doc || index < 0 || index >= (NSInteger)doc.pageCount) return 2;
        PDFPage *page = [doc pageAtIndex:index];
        CGRect media = [page boundsForBox:kPDFDisplayBoxMediaBox];
        CGRect crop = [page boundsForBox:kPDFDisplayBoxCropBox];
        if (media.size.width < 1 || media.size.height < 1) return 3;

        NSInteger rotation = page.rotation;
        BOOL turned = rotation == 90 || rotation == 270;
        if (rotation != 0) {
            CGFloat pageWidth = turned ? media.size.height : media.size.width;
            CGFloat pageHeight = turned ? media.size.width : media.size.height;
            CGFloat scale = maxWidth / pageWidth;
            NSImage *thumb = [page thumbnailOfSize:NSMakeSize(ceil(pageWidth * scale), ceil(pageHeight * scale))
                                            forBox:kPDFDisplayBoxMediaBox];
            NSBitmapImageRep *rep = [[NSBitmapImageRep alloc] initWithData:thumb.TIFFRepresentation];
            if (!rep || !writePNG(rep, outPath)) return 4;
            return 0;
        }

        BOOL subpage = crop.size.width > 40 && crop.size.height > 40
            && crop.size.width < media.size.width - 40
            && CGRectContainsRect(CGRectInset(media, -1, -1), crop);
        CGFloat pageWidth = subpage ? crop.size.width : media.size.width;
        CGFloat scale = maxWidth / pageWidth;
        NSSize size = NSMakeSize(ceil(media.size.width * scale), ceil(media.size.height * scale));
        NSBitmapImageRep *rep = [[NSBitmapImageRep alloc]
            initWithBitmapDataPlanes:NULL
            pixelsWide:(NSInteger)size.width
            pixelsHigh:(NSInteger)size.height
            bitsPerSample:8
            samplesPerPixel:4
            hasAlpha:YES
            isPlanar:NO
            colorSpaceName:NSCalibratedRGBColorSpace
            bytesPerRow:0
            bitsPerPixel:0];
        NSGraphicsContext *ctx = [NSGraphicsContext graphicsContextWithBitmapImageRep:rep];
        [NSGraphicsContext saveGraphicsState];
        [NSGraphicsContext setCurrentContext:ctx];
        [[NSColor whiteColor] set];
        NSRectFill(NSMakeRect(0, 0, size.width, size.height));
        CGContextRef cg = ctx.CGContext;
        CGContextSaveGState(cg);
        CGContextScaleCTM(cg, scale, scale);
        CGContextTranslateCTM(cg, -media.origin.x, -media.origin.y);
        [page drawWithBox:kPDFDisplayBoxMediaBox toContext:cg];
        CGContextRestoreGState(cg);
        [ctx flushGraphics];
        [NSGraphicsContext restoreGraphicsState];

        NSBitmapImageRep *out = rep;
        if (subpage) {
            CGFloat x = (crop.origin.x - media.origin.x) * scale;
            CGFloat y = (media.origin.y + media.size.height - crop.origin.y - crop.size.height) * scale;
            CGRect pixel = CGRectMake(floor(x), floor(y), ceil(crop.size.width * scale), ceil(crop.size.height * scale));
            pixel = CGRectIntersection(pixel, CGRectMake(0, 0, rep.pixelsWide, rep.pixelsHigh));
            if (pixel.size.width < 2 || pixel.size.height < 2) return 3;
            CGImageRef part = CGImageCreateWithImageInRect(rep.CGImage, pixel);
            if (!part) return 4;
            out = [[NSBitmapImageRep alloc] initWithCGImage:part];
            CGImageRelease(part);
        }
        if (!writePNG(out, outPath)) return 4;
    }
    return 0;
}
