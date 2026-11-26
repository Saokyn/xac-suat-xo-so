# -*- coding: utf-8 -*-
"""64 quẻ kép theo thứ tự Văn Vương (King Wen).

Mỗi quẻ: số 1–64, chữ Hán, tên Hán Việt (nội/ngoại quái + tên quẻ),
quẻ trên / quẻ dưới, vạch 6 hào (dưới → trên) suy ra từ hai quẻ đơn,
và lời quái (卦辭) — bản Hán cổ, kèm bản dịch ngắn tiếng Việt.

Lời tiếng Việt là diễn ý ngắn của đúng lời quái, không thêm lời đoán hiện đại.
Nguồn và cách đối chiếu: xem data/NGUON-KINHDICH-TAROT.txt.

Ghi chú cách gọi:
- Tám quẻ do một quẻ đơn chồng lên chính nó gọi là «Thuần» (Thuần Càn, Thuần Khôn…).
  Sách cũ đôi khi gọi quẻ 29 là «Tập Khảm» (theo ba chữ đầu lời quái «習坎 / Tập Khảm»).
  App giữ «Thuần Khảm» cho thống nhất với bảy quẻ thuần còn lại, và ghi chú tên cũ.
- Tên đọc từ trên xuống (ngoại quái rồi nội quái), nhưng hào đếm từ dưới lên.
"""
from __future__ import annotations

from xsxs.oracle.trigrams import TRIGRAMS, lines_to_key

# (số, chữ Hán, Hán Việt, upper_key, lower_key, lời quái Hán, lời Việt ngắn)
_RAW = [
    (1, '乾', 'Thuần Càn', 'qian', 'qian',
     '元亨利貞。',
     'Nguyên, hanh, lợi, trinh: khởi đầu lớn, thông đạt, lợi, bền giữ chính.'),
    (2, '坤', 'Thuần Khôn', 'kun', 'kun',
     '元亨，利牝馬之貞。君子有攸往，先迷後得主，利西南得朋，東北喪朋。安貞吉。',
     'Nguyên hanh; lợi sự bền như ngựa cái. Người quân tử đi: trước mê, sau được chủ. Yên và bền chính thì tốt.'),
    (3, '屯', 'Thủy Lôi Truân', 'kan', 'zhen',
     '元亨利貞，勿用有攸往，利建侯。',
     'Nguyên hanh lợi trinh; chưa nên đi xa; lợi dựng người giúp.'),
    (4, '蒙', 'Sơn Thủy Mông', 'gen', 'kan',
     '亨。匪我求童蒙，童蒙求我。初筮告，再三瀆，瀆則不告。利貞。',
     'Hanh. Không phải ta cầu kẻ chưa sáng, họ cầu ta. Bói lần đầu thì bảo; hỏi đi hỏi lại thì không. Lợi bền chính.'),
    (5, '需', 'Thủy Thiên Nhu', 'kan', 'qian',
     '有孚，光亨，貞吉。利涉大川。',
     'Có lòng tin, sáng và thông, chính thì tốt. Lợi vượt sông lớn.'),
    (6, '訟', 'Thiên Thủy Tụng', 'qian', 'kan',
     '有孚，窒惕，中吉，終凶。利見大人，不利涉大川。',
     'Có tin nhưng bị nghẽn, phải thận trọng: giữa thì tốt, đến cùng thì dữ. Lợi gặp người lớn; không lợi vượt sông lớn.'),
    (7, '師', 'Địa Thủy Sư', 'kun', 'kan',
     '貞，丈人吉，无咎。',
     'Bền chính; người từng trải cầm đầu thì tốt, không lỗi.'),
    (8, '比', 'Thủy Địa Tỷ', 'kan', 'kun',
     '吉。原筮元永貞，无咎。不寧方來，後夫凶。',
     'Tốt. Bói lại: lớn, lâu, bền chính, không lỗi. Kẻ đến sau thì dữ.'),
    (9, '小畜', 'Phong Thiên Tiểu Súc', 'xun', 'qian',
     '亨。密雲不雨，自我西郊。',
     'Hanh. Mây dày mà chưa mưa, từ郊 phía tây.'),
    (10, '履', 'Thiên Trạch Lý', 'qian', 'dui',
     '履虎尾，不咥人，亨。',
     'Giẫm đuôi hổ mà hổ không cắn người; hanh.'),
    (11, '泰', 'Địa Thiên Thái', 'kun', 'qian',
     '小往大來，吉亨。',
     'Cái nhỏ đi, cái lớn đến; tốt và hanh.'),
    (12, '否', 'Thiên Địa Bĩ', 'qian', 'kun',
     '否之匪人，不利君子貞，大往小來。',
     'Bế tắc, không phải đạo người; không lợi sự bền của người quân tử. Cái lớn đi, cái nhỏ đến.'),
    (13, '同人', 'Thiên Hỏa Đồng Nhân', 'qian', 'li',
     '同人于野，亨。利涉大川，利君子貞。',
     'Cùng người ở chốn đồng nội; hanh. Lợi vượt sông lớn; lợi sự bền của người quân tử.'),
    (14, '大有', 'Hỏa Thiên Đại Hữu', 'li', 'qian',
     '元亨。',
     'Nguyên hanh: khởi đầu lớn và thông đạt.'),
    (15, '謙', 'Địa Sơn Khiêm', 'kun', 'gen',
     '亨，君子有終。',
     'Hanh; người quân tử có sự kết thúc (giữ khiêm đến cùng).'),
    (16, '豫', 'Lôi Địa Dự', 'zhen', 'kun',
     '利建侯行師。',
     'Lợi dựng người và điều quân.'),
    (17, '隨', 'Trạch Lôi Tùy', 'dui', 'zhen',
     '元亨利貞，无咎。',
     'Nguyên hanh lợi trinh; không lỗi.'),
    (18, '蠱', 'Sơn Phong Cổ', 'gen', 'xun',
     '元亨，利涉大川。先甲三日，後甲三日。',
     'Nguyên hanh; lợi vượt sông lớn. Trước ngày Giáp ba ngày, sau ngày Giáp ba ngày.'),
    (19, '臨', 'Địa Trạch Lâm', 'kun', 'dui',
     '元亨利貞。至于八月有凶。',
     'Nguyên hanh lợi trinh. Đến tháng tám có điều dữ.'),
    (20, '觀', 'Phong Địa Quan', 'xun', 'kun',
     '盥而不薦，有孚顒若。',
     'Rửa tay chưa dâng lễ; có lòng tin, nghiêm trang.'),
    (21, '噬嗑', 'Hỏa Lôi Phệ Hạp', 'li', 'zhen',
     '亨。利用獄。',
     'Hanh. Lợi dùng vào việc xét xử.'),
    (22, '賁', 'Sơn Hỏa Bí', 'gen', 'li',
     '亨。小利有攸往。',
     'Hanh. Việc nhỏ thì lợi có chỗ đi.'),
    (23, '剝', 'Sơn Địa Bác', 'gen', 'kun',
     '不利有攸往。',
     'Không lợi có chỗ đi.'),
    (24, '復', 'Địa Lôi Phục', 'kun', 'zhen',
     '亨。出入无疾，朋來无咎。反復其道，七日來復，利有攸往。',
     'Hanh. Ra vào không hại, bạn tới không lỗi. Đi rồi trở lại đạo ấy, bảy ngày lại phục; lợi có chỗ đi.'),
    (25, '無妄', 'Thiên Lôi Vô Vọng', 'qian', 'zhen',
     '元亨利貞。其匪正有眚，不利有攸往。',
     'Nguyên hanh lợi trinh. Nếu không chính thì có họa; không lợi có chỗ đi.'),
    (26, '大畜', 'Sơn Thiên Đại Súc', 'gen', 'qian',
     '利貞，不家食吉，利涉大川。',
     'Lợi bền chính; không ăn ở nhà thì tốt; lợi vượt sông lớn.'),
    (27, '頤', 'Sơn Lôi Di', 'gen', 'zhen',
     '貞吉。觀頤，自求口實。',
     'Chính thì tốt. Xem sự nuôi dưỡng; tự tìm lấy lương thực.'),
    (28, '大過', 'Trạch Phong Đại Quá', 'dui', 'xun',
     '棟橈，利有攸往，亨。',
     'Đòn nóc võng xuống; lợi có chỗ đi; hanh.'),
    (29, '坎', 'Thuần Khảm', 'kan', 'kan',
     '習坎，有孚，維心亨，行有尚。',
     'Tập Khảm (khảm chồng khảm): có lòng tin, giữ lòng thì thông; đi có sự tôn.'),
    (30, '離', 'Thuần Ly', 'li', 'li',
     '利貞，亨。畜牝牛，吉。',
     'Lợi bền chính, hanh. Nuôi bò cái thì tốt.'),
    (31, '咸', 'Trạch Sơn Hàm', 'dui', 'gen',
     '亨，利貞，取女吉。',
     'Hanh, lợi bền chính; lấy vợ thì tốt.'),
    (32, '恆', 'Lôi Phong Hằng', 'zhen', 'xun',
     '亨，无咎，利貞，利有攸往。',
     'Hanh, không lỗi, lợi bền chính, lợi có chỗ đi.'),
    (33, '遯', 'Thiên Sơn Độn', 'qian', 'gen',
     '亨，小利貞。',
     'Hanh; sự nhỏ thì lợi bền chính.'),
    (34, '大壯', 'Lôi Thiên Đại Tráng', 'zhen', 'qian',
     '利貞。',
     'Lợi bền chính.'),
    (35, '晉', 'Hỏa Địa Tấn', 'li', 'kun',
     '康侯用錫馬蕃庶，晝日三接。',
     'Khang hầu được ban ngựa nhiều; trong một ngày tiếp ba lần.'),
    (36, '明夷', 'Địa Hỏa Minh Di', 'kun', 'li',
     '利艱貞。',
     'Lợi sự bền chính trong gian khổ.'),
    (37, '家人', 'Phong Hỏa Gia Nhân', 'xun', 'li',
     '利女貞。',
     'Lợi sự bền chính của người nữ.'),
    (38, '睽', 'Hỏa Trạch Khuê', 'li', 'dui',
     '小事吉。',
     'Việc nhỏ thì tốt.'),
    (39, '蹇', 'Thủy Sơn Kiển', 'kan', 'gen',
     '利西南，不利東北；利見大人，貞吉。',
     'Lợi phía tây-nam, không lợi đông-bắc; lợi gặp người lớn; chính thì tốt.'),
    (40, '解', 'Lôi Thủy Giải', 'zhen', 'kan',
     '利西南，无所往，其來復吉。有攸往，夙吉。',
     'Lợi phía tây-nam. Không đi, trở về thì tốt. Có chỗ đi, sớm thì tốt.'),
    (41, '損', 'Sơn Trạch Tổn', 'gen', 'dui',
     '有孚，元吉，无咎，可貞，利有攸往。曷之用？二簋可用享。',
     'Có lòng tin: rất tốt, không lỗi, có thể bền, lợi có chỗ đi. Dùng hai bát cũng đủ để tế.'),
    (42, '益', 'Phong Lôi Ích', 'xun', 'zhen',
     '利有攸往，利涉大川。',
     'Lợi có chỗ đi; lợi vượt sông lớn.'),
    (43, '夬', 'Trạch Thiên Quải', 'dui', 'qian',
     '揚于王庭，孚號，有厲，告自邑，不利即戎，利有攸往。',
     'Tuyên ở sân vua, lấy tin mà gọi; có nguy; báo từ ấp mình; không lợi dùng binh ngay; lợi có chỗ đi.'),
    (44, '姤', 'Thiên Phong Cấu', 'qian', 'xun',
     '女壯，勿用取女。',
     'Người nữ mạnh; chớ lấy người nữ ấy.'),
    (45, '萃', 'Trạch Địa Tụy', 'dui', 'kun',
     '亨。王假有廟，利見大人，亨，利貞。用大牲吉，利有攸往。',
     'Hanh. Vua đến nhà thờ; lợi gặp người lớn, hanh, lợi bền chính. Dùng tế lớn thì tốt; lợi có chỗ đi.'),
    (46, '升', 'Địa Phong Thăng', 'kun', 'xun',
     '元亨，用見大人，勿恤，南征吉。',
     'Nguyên hanh; dùng để gặp người lớn, đừng lo; đi nam thì tốt.'),
    (47, '困', 'Trạch Thủy Khốn', 'dui', 'kan',
     '亨，貞，大人吉，无咎，有言不信。',
     'Hanh, bền chính; người lớn thì tốt, không lỗi; có lời mà không được tin.'),
    (48, '井', 'Thủy Phong Tỉnh', 'kan', 'xun',
     '改邑不改井，无喪无得，往來井井。汔至，亦未繘井，羸其瓶，凶。',
     'Đổi ấp không đổi giếng; không mất không được, đi về vẫn giếng. Gần tới mà chưa kéo nước, làm hỏng bình, thì dữ.'),
    (49, '革', 'Trạch Hỏa Cách', 'dui', 'li',
     '己日乃孚。元亨利貞，悔亡。',
     'Đến ngày Kỷ mới có tin. Nguyên hanh lợi trinh; ăn năn mất đi.'),
    (50, '鼎', 'Hỏa Phong Đỉnh', 'li', 'xun',
     '元吉，亨。',
     'Rất tốt, hanh.'),
    (51, '震', 'Thuần Chấn', 'zhen', 'zhen',
     '亨。震來虩虩，笑言啞啞。震驚百里，不喪匕鬯。',
     'Hanh. Sấm đến thì sợ, rồi cười nói. Sấm kinh trăm dặm, không rớt thìa và rượu tế.'),
    (52, '艮', 'Thuần Cấn', 'gen', 'gen',
     '艮其背，不獲其身，行其庭，不見其人，无咎。',
     'Giữ ở lưng, không thấy thân mình; đi sân mà không gặp người; không lỗi.'),
    (53, '漸', 'Phong Sơn Tiệm', 'xun', 'gen',
     '女歸吉，利貞。',
     'Người nữ về nhà chồng thì tốt; lợi bền chính.'),
    (54, '歸妹', 'Lôi Trạch Quy Muội', 'zhen', 'dui',
     '征凶，无攸利。',
     'Đi đánh thì dữ; không có gì lợi.'),
    (55, '豐', 'Lôi Hỏa Phong', 'zhen', 'li',
     '亨，王假之，勿憂，宜日中。',
     'Hanh; vua đến; đừng lo; nên lúc đúng ngọ.'),
    (56, '旅', 'Hỏa Sơn Lữ', 'li', 'gen',
     '小亨，旅貞吉。',
     'Hanh nhỏ; người đi đường bền chính thì tốt.'),
    (57, '巽', 'Thuần Tốn', 'xun', 'xun',
     '小亨，利有攸往，利見大人。',
     'Hanh nhỏ; lợi có chỗ đi; lợi gặp người lớn.'),
    (58, '兌', 'Thuần Đoài', 'dui', 'dui',
     '亨，利貞。',
     'Hanh; lợi bền chính.'),
    (59, '渙', 'Phong Thủy Hoán', 'xun', 'kan',
     '亨。王假有廟，利涉大川，利貞。',
     'Hanh. Vua đến nhà thờ; lợi vượt sông lớn; lợi bền chính.'),
    (60, '節', 'Thủy Trạch Tiết', 'kan', 'dui',
     '亨。苦節不可貞。',
     'Hanh. Tiết chế khổ quá thì không nên lấy làm chính bền.'),
    (61, '中孚', 'Phong Trạch Trung Phu', 'xun', 'dui',
     '豚魚吉，利涉大川，利貞。',
     'Heo và cá (vật nhỏ, thành tín) thì tốt; lợi vượt sông lớn; lợi bền chính.'),
    (62, '小過', 'Lôi Sơn Tiểu Quá', 'zhen', 'gen',
     '亨，利貞，可小事，不可大事。飛鳥遺之音，不宜上宜下，大吉。',
     'Hanh, lợi bền chính; làm việc nhỏ được, việc lớn thì không. Chim bay để lại tiếng: không nên lên, nên xuống; rất tốt.'),
    (63, '既濟', 'Thủy Hỏa Ký Tế', 'kan', 'li',
     '亨，小利貞，初吉終亂。',
     'Hanh; sự nhỏ lợi bền chính; ban đầu tốt, cuối rồi loạn.'),
    (64, '未濟', 'Hỏa Thủy Vị Tế', 'li', 'kan',
     '亨，小狐汔濟，濡其尾，无攸利。',
     'Hanh. Cáo nhỏ gần sang sông, ướt đuôi; không có gì lợi.'),
]


def _build():
    out = []
    used_lines = set()
    for n, han, hv, upper, lower, zh, vi in _RAW:
        lo = TRIGRAMS[lower]["lines"]
        up = TRIGRAMS[upper]["lines"]
        lines = lo + up  # 6 vạch: dưới → trên
        if lines in used_lines:
            raise ValueError("Trùng vạch quẻ %s" % n)
        used_lines.add(lines)
        # Unicode ䷀ = U+4DC0 = quẻ 1
        glyph = chr(0x4DC0 + (n - 1))
        note = ""
        if n == 29:
            note = "Sách cũ đôi khi gọi Tập Khảm (theo chữ đầu lời quái)."
        out.append({
            "number": n,
            "han": han,
            "hv": hv,
            "glyph": glyph,
            "upper": upper,
            "lower": lower,
            "upper_hv": TRIGRAMS[upper]["hv"],
            "lower_hv": TRIGRAMS[lower]["hv"],
            "lines": lines,
            "line_str": "".join(str(x) for x in lines),
            "judgment_zh": zh,
            "judgment_vi": vi,
            "note": note,
        })
    if len(out) != 64 or len(used_lines) != 64:
        raise ValueError("Không đủ 64 quẻ / 64 hình vạch khác nhau.")
    return tuple(out)


HEXAGRAMS = _build()
BY_NUMBER = {h["number"]: h for h in HEXAGRAMS}
BY_LINES = {h["lines"]: h for h in HEXAGRAMS}


def lines_from_trigrams(upper: str, lower: str) -> tuple:
    return TRIGRAMS[lower]["lines"] + TRIGRAMS[upper]["lines"]


def lookup_lines(lines) -> dict:
    t = tuple(int(x) for x in lines)
    return BY_LINES[t]


def change_lines(lines, moving: list[int] | tuple[int, ...]) -> tuple:
    """moving: vị trí hào 1–6 (dưới lên). Dương động → âm, âm động → dương."""
    xs = list(lines)
    for i in moving:
        if not 1 <= i <= 6:
            raise ValueError("Hào động phải từ 1 đến 6")
        xs[i - 1] = 0 if xs[i - 1] else 1
    return tuple(xs)
