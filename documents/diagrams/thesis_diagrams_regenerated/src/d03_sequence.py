"""Diagram 3 - sequence diagram: upload and analysis of a room photograph.
Evidence: frontend/assets/js/pages/scannerPage.js (POST /api/upload, polls GET /api/upload/progress/{id}),
backend/app/api/upload.py (calls ImageProcessor.process), services/image_processor.py (process():
validator.validate -> aruco_detector.detect -> object_detector.detect -> scene_parser.parse_scored ->
room_analyser.analyse -> recommendation_service.recommend; returns ProcessingResult), recommendation_service.py
(recommend() reads Product and Feedback rows from PostgreSQL)."""
from dl import Canvas

c = Canvas("03_sequence_diagram", 6.0)
names = ["Customer", "Scanner page", "Upload router", "Image\nProcessor", "Image\nValidator", "Aruco\nDetector",
         "Object\nDetector", "Scene\nParser", "Room\nAnalyser", "Recommendation\nService"]
N = len(names)
PW = 451 / N
xs = [PW / 2 + PW * i for i in range(N)]
BW, BH = PW - 4, 26
BOT = 424
for i, (x, n) in enumerate(zip(xs, names)):
    c.box(x - BW / 2, 6, BW, BH, n, (5.0 if "Recommendation" in n else 5.8), bold=True, pad=0, wrap=False)
    c.line([(x, 6 + BH), (x, BOT)], dashed=True, lw=0.6, z=0)

y = 52
STEP = 21.5
def msg(a, b, label, ret=False, dy=STEP, self_=False):
    global y
    xa, xb = xs[a], xs[b]
    off = 3 if xb > xa else -3
    c.line([(xa + (3 if xb > xa else -3), y), (xb - off, y)], end="open", dashed=ret, lw=0.8)
    mid_x = (xa + xb) / 2
    c.text(mid_x, y - 5, label, 5.9, bg=True, italic=ret)
    y += dy

def bar(i, y0, y1):
    c.box(xs[i] - 3, y0, 6, y1 - y0, "", lw=0.7, z=3)

y0 = y
msg(0, 1, "1: choose photo, press Analyse")
msg(1, 2, "2: POST /api/upload (photo, options)")
msg(2, 3, "3: process(filename, content_type, raw_bytes)")
y3 = y - STEP
msg(3, 4, "4: validate(...)", dy=16); msg(4, 3, "photo accepted", ret=True)
msg(3, 5, "5: detect(image)", dy=16); msg(5, 3, "MarkerResult", ret=True)
msg(3, 6, "6: detect(image)", dy=16); msg(6, 3, "furniture outlines", ret=True)
msg(3, 7, "7: parse_scored(image)", dy=16); msg(7, 3, "labels, confidence", ret=True)
msg(3, 8, "8: analyse(image, boxes)", dy=16); msg(8, 3, "RoomRegions", ret=True)
msg(3, 9, "9: recommend(room_image, top_k)", dy=16)
# the recommendation service reads PostgreSQL rows itself
yr = y - 8
c.text(xs[9] - 2, yr + 9, "reads Product and\nFeedback rows\n(PostgreSQL)", 5.7, ha="right", italic=True, bg=True, tag="dbnote")
y += 16
msg(9, 3, "ranked products", ret=True, dy=22)
msg(3, 2, "ProcessingResult", ret=True)
msg(2, 1, "UploadResponse (JSON)", ret=True)
msg(1, 0, "results, empty spaces, 3D link", ret=True)
yend = y - STEP + 4
# lifeline terminations: the black X (UML destroy marker) only where a participant ends in this scenario
def xmark(i, yy, r=4.2):
    c.ax.plot([xs[i] - r, xs[i] + r], [yy - r, yy + r], color="black", lw=1.2, zorder=5, solid_capstyle="butt")
    c.ax.plot([xs[i] - r, xs[i] + r], [yy + r, yy - r], color="black", lw=1.2, zorder=5, solid_capstyle="butt")
bar(1, y0 - 8, yend + 2)
bar(2, y0 + STEP - 8, y - 2 * STEP + 6)
bar(3, y3 - 6, y - 2 * STEP + 2)
# progress loop frame between the scanner page and the router (drawn at the right of message 3 timeline)
fx0, fx1 = xs[1] - 18, xs[2] + 22
fy0 = y3 + 78
fy1 = fy0 + 52
c.box(fx0, fy0 - 8, 0, 0, "", fc="none")
c.ax.add_patch(__import__("matplotlib").patches.Rectangle((fx0, fy0), fx1 - fx0, fy1 - fy0, fc="none", ec="black", lw=0.7, ls="--", zorder=1))
c.text(fx0 + 3, fy0 + 7, "loop", 6, ha="left", bold=True, bg=True)
c.text(fx0 + 20, fy0 + 7, "[until the scan is done]", 5.8, ha="left", italic=True, bg=True)
c.line([(xs[1] + 3, fy0 + 24), (xs[2] - 3, fy0 + 24)], end="open", lw=0.8)
c.text((xs[1] + xs[2]) / 2, fy0 + 19, "GET /api/upload/progress/{id}", 5.7, bg=True)
c.line([(xs[2] - 3, fy0 + 40), (xs[1] + 3, fy0 + 40)], end="open", dashed=True, lw=0.8)
c.text((xs[1] + xs[2]) / 2, fy0 + 35, "current stage", 5.7, italic=True, bg=True)
for i in range(N):
    xmark(i, BOT - 4)
c.save()
print("y end", y)
