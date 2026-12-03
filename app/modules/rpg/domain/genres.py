from __future__ import annotations

from dataclasses import dataclass

from app.modules.rpg.schemas import GenreId, StatItem


@dataclass(frozen=True)
class GenreConfig:
    id: GenreId
    name: str
    short_name: str
    subtitle: str
    tint: str
    tint_rgb: str
    is_main: bool
    default_stats: tuple[dict, ...]
    default_inventory: tuple[str, ...]


GENRES: dict[str, GenreConfig] = {
    "kinh_di": GenreConfig(
        id="kinh_di",
        name="Kinh dị · Quy tắc",
        short_name="Kinh dị",
        subtitle="Sống sót qua quy tắc tử thần và bí mật tâm linh",
        tint="#ef4444",
        tint_rgb="239, 68, 68",
        is_main=True,
        default_stats=(
            {"key": "sinh_luc", "label": "Sinh Lực", "value": 85, "max": 100, "isKey": True},
            {"key": "tinh_than", "label": "Tinh Thần", "value": 75, "max": 100, "isKey": False},
            {"key": "may_man", "label": "May Mắn", "value": 55, "max": 100, "isKey": False},
        ),
        default_inventory=("Đèn pin gần cạn pin", "Mảnh giấy quy tắc nhàu nát"),
    ),
    "tu_tien": GenreConfig(
        id="tu_tien",
        name="Tu tiên · Huyền huyễn",
        short_name="Tu tiên",
        subtitle="Nghịch thiên cải mệnh, kiếm đạo vấn đỉnh trường sinh",
        tint="#10b981",
        tint_rgb="16, 185, 129",
        is_main=True,
        default_stats=(
            {"key": "sinh_luc", "label": "Sinh Lực", "value": 85, "max": 100, "isKey": True},
            {"key": "noi_luc", "label": "Nội Lực", "value": 65, "max": 100, "isKey": False},
            {"key": "tu_vi", "label": "Tu Vi", "value": 45, "max": 100, "isKey": False},
        ),
        default_inventory=("Ngọc bội gia truyền nứt góc", "Hồi Linh Đan (hạ phẩm)"),
    ),
    "ngon_tinh": GenreConfig(
        id="ngon_tinh",
        name="Ngôn tình · Đô thị",
        short_name="Ngôn tình",
        subtitle="Tình cảm giằng xé, bí mật thương trường và trái tim rung động",
        tint="#ec4899",
        tint_rgb="236, 72, 153",
        is_main=True,
        default_stats=(
            {"key": "hanh_phuc", "label": "Hạnh Phúc", "value": 75, "max": 100, "isKey": True},
            {"key": "suc_hut", "label": "Sức Hút", "value": 70, "max": 100, "isKey": False},
            {"key": "danh_tieng", "label": "Danh Tiếng", "value": 60, "max": 100, "isKey": False},
        ),
        default_inventory=("Thiệp mời dạ tiệc thượng lưu", "Điện thoại đầy tin nhắn chưa đọc"),
    ),
    "cung_dau": GenreConfig(
        id="cung_dau",
        name="Cung đấu · Trọng sinh",
        short_name="Cung đấu",
        subtitle="Mưu sâu kế hiểm chốn hậu cung, một bước sai vạn kiếp bất phục",
        tint="#f59e0b",
        tint_rgb="245, 158, 11",
        is_main=True,
        default_stats=(
            {"key": "sinh_luc", "label": "Sinh Lực", "value": 85, "max": 100, "isKey": True},
            {"key": "an_sung", "label": "Ân Sủng", "value": 50, "max": 100, "isKey": False},
            {"key": "the_luc", "label": "Thế Lực", "value": 45, "max": 100, "isKey": False},
        ),
        default_inventory=("Trâm bạc thử độc", "Mật thư gia tộc giấu trong tay áo"),
    ),
    "tham_tu": GenreConfig(
        id="tham_tu",
        name="Trinh thám · Phá án",
        short_name="Trinh thám",
        subtitle="Giải mã hiện trường kín, bóc trần lời nói dối tinh vi",
        tint="#38bdf8",
        tint_rgb="56, 189, 248",
        is_main=False,
        default_stats=(
            {"key": "sinh_luc", "label": "Sinh Lực", "value": 85, "max": 100, "isKey": True},
            {"key": "tri_tue", "label": "Trí Tuệ", "value": 75, "max": 100, "isKey": False},
            {"key": "manh_moi", "label": "Manh Mối", "value": 30, "max": 100, "isKey": False},
        ),
        default_inventory=("Sổ tay ghi chép hiện trường", "Kính lúp & găng tay vải"),
    ),
    "vien_tuong": GenreConfig(
        id="vien_tuong",
        name="Viễn tưởng · Cyberpunk",
        short_name="Viễn tưởng",
        subtitle="Thành phố neon, ký ức số hóa và cuộc nổi dậy trước siêu tập đoàn",
        tint="#8b5cf6",
        tint_rgb="139, 92, 246",
        is_main=False,
        default_stats=(
            {"key": "sinh_luc", "label": "Sinh Lực", "value": 85, "max": 100, "isKey": True},
            {"key": "cong_nghe", "label": "Công Nghệ", "value": 70, "max": 100, "isKey": False},
            {"key": "nang_luong", "label": "Năng Lượng", "value": 80, "max": 100, "isKey": False},
        ),
        default_inventory=("Chip giải mã thần kinh đời cũ", "Áo khoác chống quét sinh trắc"),
    ),
    "hau_tan_the": GenreConfig(
        id="hau_tan_the",
        name="Hậu tận thế · Sinh tồn",
        short_name="Tận thế",
        subtitle="Đổ nát hoang tàn, vật tư khan hiếm và ranh giới nhân tính",
        tint="#f97316",
        tint_rgb="249, 115, 22",
        is_main=False,
        default_stats=(
            {"key": "sinh_luc", "label": "Sinh Lực", "value": 80, "max": 100, "isKey": True},
            {"key": "vat_tu", "label": "Vật Tư", "value": 55, "max": 100, "isKey": False},
            {"key": "tinh_than", "label": "Tinh Thần", "value": 70, "max": 100, "isKey": False},
        ),
        default_inventory=("Dao sinh tồn", "2 chai nước sạch", "Máy bộ đàm nhiễu sóng"),
    ),
    "tu_do": GenreConfig(
        id="tu_do",
        name="Thế giới Tự do",
        short_name="Tự do",
        subtitle="Bất kỳ bối cảnh nào trí tưởng tượng của bạn vẽ nên",
        tint="#06b6d4",
        tint_rgb="6, 182, 212",
        is_main=False,
        default_stats=(
            {"key": "sinh_luc", "label": "Sinh Lực", "value": 85, "max": 100, "isKey": True},
            {"key": "ky_nang", "label": "Kỹ Năng", "value": 65, "max": 100, "isKey": False},
            {"key": "may_man", "label": "May Mắn", "value": 60, "max": 100, "isKey": False},
        ),
        default_inventory=("Vật kỷ niệm đặc biệt", "Bản đồ cũ"),
    ),
}

MAIN_GENRE_IDS = ("kinh_di", "tu_tien", "ngon_tinh", "cung_dau")


def get_genre_config(genre: str) -> GenreConfig:
    return GENRES.get(genre, GENRES["tu_do"])


def clone_default_stats(genre: str) -> list[StatItem]:
    cfg = get_genre_config(genre)
    return [StatItem(**s) for s in cfg.default_stats]
