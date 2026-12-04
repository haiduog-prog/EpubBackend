"""Văn phong riêng của từng thể loại, ghép được khi một truyện pha nhiều thể loại.

Module thuần, không I/O. Mỗi thể loại có giọng kể (chỉ thể loại chính dùng) và các phần
ghép được (cách dựng cảnh, luật đặc thù, hướng lựa chọn, điều cần tránh). Khi pha trộn,
thể loại chính quyết định giọng kể, từ vựng và xưng hô; thể loại phụ chỉ góp phần ghép được.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.modules.rpg.domain.genres import GENRES, get_genre_config

MAX_SECONDARY_GENRES = 2
DEFAULT_TURN_TEMPERATURE = 0.9


@dataclass(frozen=True)
class GenreStyle:
    voice: str
    """Giọng kể, nhịp câu, từ vựng, xưng hô. Chỉ lấy từ thể loại chính."""
    scene: str
    """Cách dựng cảnh trong một lượt."""
    mechanics: tuple[str, ...]
    """Luật đặc thù của thể loại, AI phải giữ."""
    choices: str
    """Hướng gợi ý cho 3 lựa chọn."""
    avoid: tuple[str, ...]
    """Lỗi logic hay lỗi cảm xúc cần tránh. Không đặt luật ngôn ngữ ở đây (ngôn ngữ thuộc voice)."""
    sample: str = ""
    """Một hai câu giọng mẫu để AI cảm nhận giọng văn, không được chép lại."""
    secret_requirements: str = ""
    """Bí mật ẩn mà prompt mở màn PHẢI ghi rõ, để sự thật cốt lõi cố định suốt truyện."""
    temperature: float = DEFAULT_TURN_TEMPERATURE
    phase_notes: tuple[str, ...] = ()
    """Nhịp lộ bí mật theo chặng, đúng 3 câu: trước ĐẢO CHIỀU GIỮA TRUYỆN; từ đó tới hết KHOẢNH KHẮC ĐEN TỐI;
    sau KHOẢNH KHẮC ĐEN TỐI. Được nhắc lại trong nhiệm vụ đạo diễn của từng lượt, sát hành động của người chơi."""
    opening_cast: str = ""
    """Yêu cầu riêng cho các NPC mở màn của truyện tự tạo."""


GENRE_STYLES: dict[str, GenreStyle] = {
    "kinh_di": GenreStyle(
        voice=(
            "Câu ngắn, lạnh, nhiều khoảng lặng. Tả bằng giác quan cụ thể (âm thanh, mùi, nhiệt độ, "
            "một chi tiết lệch khỏi bình thường) thay vì dùng tính từ như \"đáng sợ\", \"kinh hoàng\". "
            "Gợi nhiều hơn tả: nỗi sợ nằm ở cái chưa nhìn rõ."
        ),
        scene=(
            "Căng thẳng tăng dần trong lượt: bình thường, rồi một chi tiết sai lệch nhỏ, rồi xác nhận có điều "
            "không đúng. Kết lượt bằng một chi tiết bất thường chưa được giải thích."
        ),
        mechanics=(
            "Quy tắc là luật cứng: vi phạm quy tắc phải trả giá cụ thể và nhất quán. Có thể có quy tắc giả "
            "hoặc mâu thuẫn, nhưng phải có manh mối để người chơi phân biệt.",
            "Thực thể dị thường hành động theo logic riêng, không tùy tiện; người chơi tỉnh táo luôn có cơ hội sống sót.",
            "Chứng kiến dị tượng gây hoảng loạn; nếu truyện có chỉ số tinh thần thì giảm chỉ số đó. Khi tinh thần thấp, "
            "lời dẫn có thể nhiễu (nghe nhầm, nhìn nhầm), nhưng không được đổi những sự thật đã xác nhận, và không "
            "ghi điều nghe nhầm, nhìn nhầm vào ký ức như sự kiện đã xác nhận.",
        ),
        choices="tuân thủ hay thử phá quy tắc, ẩn nấp, lần theo dấu vết, đối thoại thận trọng với người hoặc vật khả nghi",
        avoid=(
            "dọa giật mình rẻ tiền lặp lại nhiều lượt",
            "giải thích hết bản chất dị thường quá sớm",
            "máu me thừa thãi không phục vụ câu chuyện",
        ),
        sample="Tiếng nước nhỏ giọt bỗng dừng. Trong im lặng, bạn nghe rõ có tiếng thở ngay sau cánh cửa.",
        secret_requirements=(
            "Sự thật ẩn phải ghi rõ: bản chất thật của thực thể hoặc hiện tượng dị thường, quy tắc nào là "
            "thật, quy tắc nào là bẫy, và manh mối để phân biệt chúng."
        ),
        phase_notes=(
            "Chưa giải thích bản chất dị thường; chỉ cho thấy hệ quả của nó và các quy tắc, kể cả quy tắc bẫy.",
            "Hé lộ dần quy tắc nào thật, quy tắc nào là bẫy, qua thử nghiệm và cái giá người chơi phải trả.",
            "Được hé lộ bản chất thật của dị thường, qua những gì người chơi tự tìm ra.",
        ),
        temperature=0.9,
    ),
    "tu_tien": GenreStyle(
        voice=(
            "Giọng cổ phong, trang trọng, câu dài ngắn đan xen như văn tiên hiệp. Dùng từ Hán Việt hợp thể loại "
            "(linh khí, đan điền, cảnh giới, pháp bảo, tông môn, đạo tâm). Xưng hô trong lời thoại giữa các nhân vật theo lối cổ: "
            "tại hạ, đạo hữu, sư huynh, sư tôn, tiền bối, vãn bối, lão phu, ngươi, ta; lời dẫn vẫn luôn gọi nhân vật "
            "chính là \"Bạn\". Không dùng từ ngữ đời sống hiện đại, trừ khi luật thế "
            "giới của truyện là tu tiên giữa đô thị hiện đại."
        ),
        scene=(
            "Tả chiêu thức, linh lực và uy áp bằng hình ảnh mạnh kèm hệ quả thấy được (đá vỡ, không khí đông cứng, "
            "cây cối rạp xuống). Giao chiến phải có chiến thuật, không chỉ so sức mạnh."
        ),
        mechanics=(
            "Thứ bậc cảnh giới là luật cứng: chênh lệch lớn thì không thể thắng trực diện, chỉ thắng bằng mưu kế, "
            "pháp bảo, địa thế hoặc một cái giá đắt. Giữ đúng hệ thống cảnh giới đã có trong luật thế giới; nếu chưa "
            "có thì theo thứ bậc quen thuộc của thể loại.",
            "Đột phá cần tích lũy, cơ duyên hoặc nguy hiểm thật; không đột phá liên tiếp vô cớ.",
            "Giới tu chân tôn trọng thực lực: tông môn, thế lực, nhân quả và ân oán có hệ quả lâu dài.",
        ),
        choices="tu luyện, giao chiến, tìm cơ duyên, ứng xử với tông môn và tiền bối, lộ hay giấu thực lực",
        avoid=(
            "nhân vật chính vô địch dễ dàng",
            "kẻ địch ngu ngốc chỉ để làm nền",
        ),
        sample=(
            "Linh khí quanh đan điền cuộn lên như sóng ngầm. Trên đài cao, lão giả áo xám khẽ phất tay áo, "
            "cả quảng trường lập tức lặng như tờ."
        ),
        temperature=0.9,
    ),
    "ngon_tinh": GenreStyle(
        voice=(
            "Mềm mại, giàu nội tâm, câu văn có nhịp cảm xúc. Tả ánh mắt, cử chỉ nhỏ, khoảng lặng giữa hai người. "
            "Thoại tự nhiên, có ẩn ý; trong lời thoại xưng hô đời thường (anh, em, cô, cậu, tôi) đúng theo quan hệ đang có; lời dẫn vẫn gọi nhân vật chính là \"Bạn\"."
        ),
        scene=(
            "Mỗi cảnh xoay quanh một khoảnh khắc cảm xúc: hiểu lầm, rung động, ghen tuông, chọn giữa tình và lý. "
            "Bối cảnh (dạ tiệc, văn phòng, mưa đêm) phục vụ cảm xúc."
        ),
        mechanics=(
            "Quan hệ tiến triển từ từ và có lý do; hảo cảm không tăng vọt vì một hành động đơn lẻ.",
            "Tình địch và người thứ ba có động cơ, chiều sâu riêng, không phản diện một màu.",
            "Bí mật gia đình và thương trường có hệ quả thật tới danh tiếng và hạnh phúc.",
        ),
        choices="thổ lộ hay giữ kín, đối mặt hay né tránh, tin hay nghi ngờ, giữ thể diện hay hạ mình",
        avoid=(
            "câu sến súa sáo rỗng lặp lại (tim đập loạn nhịp, đỏ mặt mỗi lượt)",
            "nhân vật chỉ là công cụ thụ động cho người kia",
            "mô tả cảnh nóng",
        ),
        sample="Ly cà phê đã nguội từ lâu. Người đối diện vẫn im lặng, xoay chiếc nhẫn trên ngón tay như đang cân nhắc một câu khó nói.",
        temperature=0.9,
    ),
    "cung_dau": GenreStyle(
        voice=(
            "Cổ phong cung đình, lời lẽ trau chuốt, lễ nghi chặt chẽ. Xưng hô trong lời thoại đúng thứ bậc: bổn cung, thần thiếp, "
            "nô tì, hoàng thượng, nương nương, ai gia; lời dẫn vẫn luôn gọi nhân vật chính là \"Bạn\". Thoại nhiều tầng nghĩa: lời khen có thể là lời đe dọa. "
            "Không dùng từ ngữ hiện đại."
        ),
        scene=(
            "Tả chi tiết nhỏ mang ý nghĩa lớn: màu y phục, món quà, chén trà, ánh mắt của cung nữ. "
            "Căng thẳng đến từ những điều không được nói ra."
        ),
        mechanics=(
            "Mưu kế phải có đường dây nhân quả rõ: ai hưởng lợi, ai có cơ hội, bằng chứng nào. Không thắng nhờ may mắn trời cho.",
            "Thứ bậc và lễ nghi là luật cứng: vượt quyền hay thất lễ đều có hậu quả.",
            "Mỗi phi tần, quan lại có phe phái và lợi ích riêng; đồng minh có thể trở mặt khi lợi ích thay đổi.",
            "Trọng sinh (nếu luật thế giới có): nhân vật chính chỉ nhớ những gì luật thế giới cho biết về kiếp trước, "
            "và diễn biến có thể lệch khỏi ký ức đó.",
        ),
        choices="nói khéo, kết minh, thu thập chứng cứ, nhẫn nhịn hay phản kích",
        avoid=(
            "kẻ địch lộ mưu quá dễ",
            "giải quyết xung đột trong cung bằng bạo lực trực diện thiếu hợp lý",
        ),
        sample="Hoàng hậu mỉm cười, tự tay rót trà mời từng người. Chén trà thơm lừng, nhưng không ai dám nâng lên trước.",
        secret_requirements=(
            "Sự thật ẩn phải ghi rõ: kẻ chủ mưu, động cơ, đường dây mưu kế (ai làm gì, lúc nào) và các "
            "chứng cứ có thể tìm được. Kẻ chủ mưu phải có vẻ ngoài vô hại hoặc đáng tin, và ít nhất một phe khác "
            "cũng có lý do bị nghi."
        ),
        phase_notes=(
            "Chưa để chứng cứ nào chỉ thẳng vào kẻ chủ mưu; nghi ngờ rải ra nhiều phe, kẻ chủ mưu cư xử như mọi người khác.",
            "Lộ dần đường dây mưu kế qua người trung gian và chứng cứ gián tiếp, chưa đủ để vạch mặt kẻ chủ mưu.",
            "Được lộ chứng cứ nối đường dây với kẻ chủ mưu, qua những gì người chơi tự điều tra.",
        ),
        temperature=0.85,
    ),
    "tham_tu": GenreStyle(
        voice=(
            "Câu gọn, chính xác, lạnh và đầy quan sát. Tả chi tiết cụ thể kiểm chứng được (vết bùn, giờ trên biên lai, "
            "vết xước mới). Suy luận của nhân vật chính hiện ra qua hành động điều tra, không qua độc thoại dài."
        ),
        scene="Mỗi lượt thêm hoặc làm rõ ít nhất một manh mối, lời khai hay mâu thuẫn. Hiện trường và nhân chứng đều kiểm tra lại được.",
        mechanics=(
            "Chơi đẹp: mọi manh mối cần để phá án được cài sẵn từ sớm ở nơi người chơi có thể tự tìm thấy bằng điều tra, "
            "ban đầu ở dạng chưa rõ nghĩa; không để NPC tự khai hộ. Hung thủ phải là người đã xuất hiện trong truyện.",
            "Sự thật vụ án cố định từ đầu (theo luật thế giới và dàn ý), không đổi hung thủ giữa chừng. Lời khai có thể "
            "sai hoặc dối, nhưng vật chứng luôn nhất quán.",
            "Không phá án bằng linh cảm, trùng hợp hay yếu tố siêu nhiên (trừ khi luật thế giới có). Kết luận phải dựa "
            "trên chứng cứ người chơi đã thu thập.",
            "Buộc tội sai người hoặc thiếu chứng cứ phải có hậu quả.",
            "Nhịp nghi ngờ: trước ĐẢO CHIỀU GIỮA TRUYỆN, manh mối chỉ thu hẹp danh sách nghi phạm hoặc hướng nghi ngờ "
            "sang nghi phạm giả; từ ĐẢO CHIỀU GIỮA TRUYỆN tới KHOẢNH KHẮC ĐEN TỐI, loại dần nghi phạm giả và lộ dần "
            "thủ pháp; mảnh ghép nối manh mối với hung thủ thật chỉ lộ ra sau KHOẢNH KHẮC ĐEN TỐI. "
            "Nhiệm vụ đạo diễn của mỗi lượt ghi rõ lượt đó đang ở chặng nào.",
        ),
        choices="khám hiện trường, thẩm vấn, đối chiếu lời khai, kiểm chứng giả thuyết, giăng bẫy nghi phạm",
        avoid=(
            "manh mối then chốt xuất hiện từ hư không ở cao trào",
            "nhân vật chính tự nhiên \"biết\" hung thủ",
            "giảng giải suy luận dài dòng thay cho hành động",
        ),
        sample="Trên mép bàn có một vòng nước mờ, vừa bằng đáy ly. Nhưng trong phòng không có cái ly nào.",
        secret_requirements=(
            "Sự thật vụ án phải ghi rõ: hung thủ (một nhân vật sẽ xuất hiện sớm trong "
            "truyện), động cơ, thủ pháp, dòng thời gian thật của vụ án, và 3–4 manh mối then chốt kèm nơi đặt từng "
            "manh mối. Lúc mới tìm thấy, mỗi manh mối then chốt phải khớp với ít nhất hai người (ví dụ thứ nhiều người "
            "cùng dùng, dấu vết ai cũng có thể để lại); ghi kèm chi tiết phụ tìm được về sau giúp nối nó với riêng hung "
            "thủ, và chặng được lộ chi tiết phụ đó (sau ĐẢO CHIỀU GIỮA TRUYỆN hoặc sau KHOẢNH KHẮC ĐEN TỐI). "
            "Phải có thêm 2–3 nghi phạm khác, mỗi người có động cơ hợp lý, một điều đang che giấu (không phải tội giết "
            "người) và ít nhất một manh mối gây nhiễu hướng nghi ngờ về phía họ. Đây là sự thật cố định, các lượt sau "
            "không được đổi."
        ),
        phase_notes=(
            "Chưa được để manh mối, lời khai hay hành vi nào chỉ về riêng hung thủ: mỗi điều mới phát hiện phải khớp "
            "với ít nhất hai người hoặc hướng nghi ngờ sang nghi phạm giả, và hung thủ cư xử như mọi nghi phạm khác. "
            "Nghi phạm giả trong luật thế giới mà chưa có trong danh sách Quan hệ NPC thì cho xuất hiện sớm.",
            "Loại dần nghi phạm giả bằng chứng cứ kiểm chứng được và lộ dần thủ pháp; nghi ngờ có thể thu hẹp về phía "
            "hung thủ nhưng chưa đủ để kết luận: chưa có chứng cứ nào chỉ đích danh hung thủ, và hung thủ chưa bị dồn "
            "tới mức bỏ trốn, tự thú hay bị bắt.",
            "Được lộ mảnh ghép nối manh mối với hung thủ thật, qua những gì người chơi tự điều tra.",
        ),
        opening_cast=(
            "Trong 2 NPC mở màn có ít nhất một nghi phạm giả; nếu hung thủ là một trong hai thì cả hai đều phải có "
            "điểm đáng ngờ ngang nhau."
        ),
        temperature=0.75,
    ),
    "vien_tuong": GenreStyle(
        voice=(
            "Nhịp nhanh, sắc, giàu hình ảnh công nghệ hợp bối cảnh: đô thị neon và cấy ghép, mạng lưới dữ liệu, hay "
            "tàu và trạm không gian, tùy luật thế giới. Thoại cộc, gọn. Thuật ngữ công nghệ luôn viết bằng tiếng Việt "
            "hoặc từ mượn đã Việt hóa phổ biến (chip, neon, rô-bốt); không dùng từ tiếng Anh nguyên dạng."
        ),
        scene="Mỗi cảnh cho thấy công nghệ định hình đời sống và quyền lực trong thế giới truyện.",
        mechanics=(
            "Công nghệ vận hành theo luật đã thiết lập, có giới hạn và cái giá (năng lượng, dấu vết, rủi ro); không có công nghệ phép màu.",
            "Các thế lực lớn trong thế giới (tập đoàn, chính quyền, băng nhóm...) phản ứng với hành động của người chơi.",
            "Chủ đề nhân tính: cái giá khi con người dựa vào hoặc hòa làm một với máy móc.",
        ),
        choices="khai thác công nghệ, xâm nhập, đàm phán với các thế lực, chiến đấu hay rút lui",
        avoid=(
            "công nghệ giải quyết vấn đề mà không tốn gì",
            "giảng giải kỹ thuật dài dòng thay cho hành động",
        ),
        sample="Bảng hiệu bên đường chớp tắt lệch một nhịp. Bạn hiểu ngay: có ai đó vừa chạm vào mạng lưới quanh đây.",
        temperature=0.9,
    ),
    "hau_tan_the": GenreStyle(
        voice=(
            "Thô ráp, khô, thực tế. Tả sự thiếu thốn bằng con số cụ thể: số viên đạn, ngụm nước, vết thương bắt đầu "
            "nhiễm trùng. Thoại ngắn, mệt mỏi, cảnh giác."
        ),
        scene="Mỗi lượt có áp lực sinh tồn: tài nguyên, thời tiết, kẻ săn mồi, con người khác. Không nơi nào an toàn lâu dài.",
        mechanics=(
            "Tài nguyên khan hiếm là luật cứng: dùng là mất, kiếm được luôn kèm rủi ro.",
            "Vết thương và mệt mỏi tích lũy, không tự lành sau một lượt.",
            "Con người nguy hiểm ngang quái vật: mỗi người lạ đều có nhu cầu riêng và có thể phản bội.",
            "Lựa chọn đạo đức có cái giá thật.",
        ),
        choices="tìm vật tư, ẩn nấp, di chuyển, thương lượng hay cướp đoạt, cứu người hay bỏ mặc",
        avoid=("vật tư dồi dào vô lý", "tô vẽ bạo lực thành anh hùng"),
        sample="Bạn lắc chai nước. Còn chừng hai ngụm. Cuối con phố, tiếng kim loại kéo lê trên nhựa đường mỗi lúc một gần.",
        temperature=0.9,
    ),
    "tu_do": GenreStyle(
        voice=(
            "Chọn giọng kể, từ vựng và xưng hô hợp với thời đại và không khí của thế giới mà người chơi đặt ra, "
            "rồi giữ nhất quán suốt truyện."
        ),
        scene="Dựng thế giới qua chi tiết cụ thể; mỗi lượt mở thêm một phần thế giới gắn với hành động của người chơi.",
        mechanics=(
            "Luật của thế giới (phép thuật, công nghệ, xã hội) đã thiết lập thì không phá vỡ; mọi năng lực đều có giới hạn và cái giá.",
        ),
        choices="hành động, đối thoại, khám phá, hợp với tình huống",
        avoid=("trộn văn phong của các thời đại trái ngược khi bối cảnh không cho phép",),
        temperature=0.9,
    ),
}


def get_genre_style(genre: str) -> GenreStyle:
    return GENRE_STYLES.get(genre, GENRE_STYLES["tu_do"])


def _secondary_ids(primary: str, secondary: Sequence[str] | str) -> list[str]:
    if isinstance(secondary, str):
        secondary = (secondary,)
    result: list[str] = []
    for genre in secondary:
        if genre in GENRES and genre not in ("tu_do", primary) and genre not in result:
            result.append(genre)
    return result[:MAX_SECONDARY_GENRES]


def compose_genre_style(
    primary: str,
    secondary: Sequence[str] | str = (),
    *,
    include_sample: bool = True,
    include_ending: bool = True,
) -> str:
    """Khối văn phong cho prompt. Thể loại chính đủ mọi phần; thể loại phụ chỉ góp cảnh và luật."""
    primary_cfg = get_genre_config(primary)
    style = get_genre_style(primary_cfg.id)
    extras = _secondary_ids(primary_cfg.id, secondary)

    lines = [
        f"Thể loại chính: {primary_cfg.name}",
        f"- Giọng kể: {style.voice}",
        f"- Dựng cảnh: {style.scene}",
        "- Luật đặc thù:",
        *(f"  + {rule}" for rule in style.mechanics),
    ]
    choice_hints = [style.choices]
    avoid = list(style.avoid)

    for genre in extras:
        cfg = get_genre_config(genre)
        extra = get_genre_style(genre)
        lines.append(
            f"Yếu tố pha thêm từ {cfg.name} (chỉ góp cảnh và luật, không đổi giọng kể, không cần xuất hiện ở mọi lượt):"
        )
        lines.append(f"- Dựng cảnh: {extra.scene}")
        lines.append("- Luật đặc thù:")
        lines.extend(f"  + {rule}" for rule in extra.mechanics)
        choice_hints.append(extra.choices)
        avoid.extend(a for a in extra.avoid if a not in avoid)

    lines.append("Áp dụng chung:")
    lines.append(f"- Gợi ý hướng cho 3 lựa chọn, chỉ khi hợp tình huống: {'; '.join(choice_hints)}.")
    lines.append(f"- Tránh: {'; '.join(avoid)}.")
    if extras:
        lines.append(
            "- Khi pha trộn: giọng kể, từ vựng và xưng hô theo thể loại chính. Nếu các thể loại mâu thuẫn, "
            "ưu tiên luật thế giới của truyện, rồi tới thể loại chính."
        )
    if include_ending:
        lines.append(
            "- Lượt kết truyện (victory hoặc bad_ending): bỏ qua các yêu cầu \"mỗi lượt\" ở trên, "
            "viết đoạn kết trọn vẹn bằng câu hoàn chỉnh."
        )
    if include_sample and style.sample:
        lines.append(f"- Giọng mẫu (chỉ để cảm nhận giọng văn, KHÔNG chép lại câu chữ hay chi tiết): {style.sample}")
    return "\n".join(lines)


def _genre_ids(primary: str, secondary: Sequence[str] | str) -> list[str]:
    primary_id = get_genre_config(primary).id
    return [primary_id, *_secondary_ids(primary_id, secondary)]


def genre_story_rules(primary: str, secondary: Sequence[str] | str = ()) -> str:
    """Luật đặc thù dùng khi lập dàn ý: chỉ phần ảnh hưởng tới cốt truyện, không có giọng kể."""
    rules = [rule for genre in _genre_ids(primary, secondary) for rule in get_genre_style(genre).mechanics]
    return "\n".join(f"- {rule}" for rule in rules)


def genre_secret_requirements(primary: str, secondary: Sequence[str] | str = ()) -> str:
    """Yêu cầu về bí mật ẩn cho prompt mở màn; rỗng nếu thể loại không đòi gì thêm."""
    parts = [get_genre_style(g).secret_requirements for g in _genre_ids(primary, secondary)]
    return " ".join(p for p in parts if p)


def genre_phase_notes(primary: str, phase: int, secondary: Sequence[str] | str = ()) -> list[str]:
    """Câu nhắc nhịp lộ bí mật của các thể loại cho một chặng (0, 1 hoặc 2)."""
    notes: list[str] = []
    for genre in _genre_ids(primary, secondary):
        style = get_genre_style(genre)
        if len(style.phase_notes) > phase >= 0:
            notes.append(f"{get_genre_config(genre).name}: {style.phase_notes[phase]}")
    return notes


_OUTLINE_BEATS_BY_PHASE = ("inciting", "midpoint và dark_moment", "climax")


def genre_outline_pacing(primary: str, secondary: Sequence[str] | str = ()) -> str:
    """Nhịp lộ bí mật áp vào từng mốc của dàn ý; rỗng nếu thể loại không có nhịp riêng.

    Chặng 0 (trước đảo chiều) chứa mốc inciting, chặng 1 chứa midpoint và dark_moment, chặng 2 chứa climax,
    khớp với `story_phase`.
    """
    lines: list[str] = []
    for genre in _genre_ids(primary, secondary):
        notes = get_genre_style(genre).phase_notes
        if len(notes) != len(_OUTLINE_BEATS_BY_PHASE):
            continue
        lines.append(f"{get_genre_config(genre).name}:")
        lines.extend(f"  + {beats}: {note}" for beats, note in zip(_OUTLINE_BEATS_BY_PHASE, notes))
    return "\n".join(lines)


def genre_opening_cast(primary: str, secondary: Sequence[str] | str = ()) -> str:
    parts = [get_genre_style(g).opening_cast for g in _genre_ids(primary, secondary)]
    return " ".join(p for p in parts if p)


def genre_temperature(primary: str) -> float:
    return get_genre_style(get_genre_config(primary).id).temperature
