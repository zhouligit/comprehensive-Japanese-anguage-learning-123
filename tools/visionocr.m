#import <Foundation/Foundation.h>
#import <AppKit/AppKit.h>
#import <Vision/Vision.h>

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc < 2) return 1;
        NSString *path = [NSString stringWithUTF8String:argv[1]];
        NSMutableArray *langs = [NSMutableArray array];
        if (argc >= 3) {
            for (NSString *part in [[NSString stringWithUTF8String:argv[2]] componentsSeparatedByString:@","]) {
                if (part.length) [langs addObject:part];
            }
        }
        if (!langs.count) {
            [langs addObjectsFromArray:@[@"ja-JP", @"zh-Hans"]];
        }
        NSImage *image = [[NSImage alloc] initWithContentsOfFile:path];
        if (!image) return 2;
        CGImageRef cg = [image CGImageForProposedRect:NULL context:nil hints:nil];
        if (!cg) return 3;
        VNRecognizeTextRequest *req = [[VNRecognizeTextRequest alloc] init];
        req.recognitionLevel = VNRequestTextRecognitionLevelAccurate;
        req.recognitionLanguages = langs;
        req.usesLanguageCorrection = YES;
        VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:cg options:@{}];
        NSError *err = nil;
        if (![handler performRequests:@[req] error:&err]) {
            fprintf(stderr, "%s\n", err.localizedDescription.UTF8String);
            return 4;
        }
        printf("[\n");
        BOOL first = YES;
        for (VNRecognizedTextObservation *obs in req.results) {
            VNRecognizedText *best = [obs topCandidates:1].firstObject;
            if (!best) continue;
            CGRect box = obs.boundingBox;
            NSString *text = best.string;
            text = [text stringByReplacingOccurrencesOfString:@"\\" withString:@"\\\\"];
            text = [text stringByReplacingOccurrencesOfString:@"\"" withString:@"\\\""];
            text = [[text componentsSeparatedByCharactersInSet:[NSCharacterSet newlineCharacterSet]] componentsJoinedByString:@" "];
            if (!first) printf(",\n");
            first = NO;
            printf("{\"t\":\"%s\",\"x\":%.4f,\"y\":%.4f,\"w\":%.4f,\"h\":%.4f}",
                   text.UTF8String, box.origin.x, box.origin.y, box.size.width, box.size.height);
        }
        printf("\n]\n");
    }
    return 0;
}
