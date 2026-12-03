import type { GenreId, MainGenreId, ProtagonistProfile, StatItem } from "./types";

export interface GenrePresetIdea {
  title: string;
  protagonist: ProtagonistProfile;
  worldSetting: string;
  goal: string;
}

export interface GenreConfig {
  id: GenreId;
  name: string;
  shortName: string;
  subtitle: string;
  tint: string;
  tintRgb: string;
  bgGlow: string;
  isMain: boolean;
  defaultStats: StatItem[];
  defaultInventory: string[];
  presetIdeas: GenrePresetIdea[];
}

export const GENRES: Record<GenreId, GenreConfig> = {
  kinh_di: {
    id: "kinh_di",
    name: "Kinh dị · Quy tắc",
    shortName: "Kinh dị",
    subtitle: "Sống sót qua quy tắc tử thần và bí mật tâm linh",
    tint: "#ef4444",
    tintRgb: "239, 68, 68",
    bgGlow: "rgba(239, 68, 68, 0.16)",
    isMain: true,
    defaultStats: [
      { key: "sinh_luc", label: "Sinh Lực", value: 85, max: 100, isKey: true },
      { key: "tinh_than", label: "Tinh Thần", value: 75, max: 100, isKey: false },
      { key: "may_man", label: "May Mắn", value: 55, max: 100, isKey: false },
    ],
    defaultInventory: ["Đèn pin gần cạn pin", "Mảnh giấy quy tắc nhàu nát"],
    presetIdeas: [
      {
        title: "Phòng Trực Bệnh Viện Cũ Số 7",
        protagonist: {
          name: "Minh Khang",
          role: "Bác sĩ thực tập trực đêm",
          personality: "Điềm tĩnh, hay để ý tiểu tiết",
          flaw: "Dễ mất bình tĩnh khi nghe tiếng gọi tên mình trong bóng tối",
        },
        worldSetting:
          "Khu nội trú tầng 4 bỏ hoang suốt 10 năm bỗng phát tín hiệu chuông cấp cứu lúc 2 giờ 15 sáng, kèm 4 dòng quy tắc dán ngược sau cửa thang máy.",
        goal: "Sống sót đến 6 giờ sáng và tìm ra bệnh nhân số 404 thực sự là ai.",
      },
    ],
  },
  tu_tien: {
    id: "tu_tien",
    name: "Tu tiên · Huyền huyễn",
    shortName: "Tu tiên",
    subtitle: "Nghịch thiên cải mệnh, kiếm đạo vấn đỉnh trường sinh",
    tint: "#10b981",
    tintRgb: "16, 185, 129",
    bgGlow: "rgba(16, 185, 129, 0.16)",
    isMain: true,
    defaultStats: [
      { key: "sinh_luc", label: "Sinh Lực", value: 85, max: 100, isKey: true },
      { key: "noi_luc", label: "Nội Lực", value: 65, max: 100, isKey: false },
      { key: "tu_vi", label: "Tu Vi", value: 45, max: 100, isKey: false },
    ],
    defaultInventory: ["Ngọc bội gia truyền nứt góc", "Hồi Linh Đan (hạ phẩm)"],
    presetIdeas: [
      {
        title: "Kiếm Tu Vô Danh Ở Bắc Hoang",
        protagonist: {
          name: "Lâm Trầm",
          role: "Đệ tử ký danh bị trục xuất khỏi Thanh Vân Tông",
          personality: "Kiên nghị, trọng ân oán, ẩn nhẫn chờ thời",
          flaw: "Đan điền từng bị tổn thương, vận công quá sức dễ phản phệ",
        },
        worldSetting:
          "Bí cảnh Kiếm Mộ nghìn năm mở ra ở Bắc Hoang, các đại tông môn đổ về tranh đoạt tàn kiếm Thái Sơ.",
        goal: "Khôi phục căn cơ, đoạt cơ duyên Kiếm Mộ và rửa sạch mối nhục năm xưa.",
      },
    ],
  },
  ngon_tinh: {
    id: "ngon_tinh",
    name: "Ngôn tình · Đô thị",
    shortName: "Ngôn tình",
    subtitle: "Tình cảm giằng xé, bí mật thương trường và trái tim rung động",
    tint: "#ec4899",
    tintRgb: "236, 72, 153",
    bgGlow: "rgba(236, 72, 153, 0.16)",
    isMain: true,
    defaultStats: [
      { key: "hanh_phuc", label: "Hạnh Phúc", value: 75, max: 100, isKey: true },
      { key: "suc_hut", label: "Sức Hút", value: 70, max: 100, isKey: false },
      { key: "danh_tieng", label: "Danh Tiếng", value: 60, max: 100, isKey: false },
    ],
    defaultInventory: ["Thiệp mời dạ tiệc thượng lưu", "Điện thoại đầy tin nhắn chưa đọc"],
    presetIdeas: [
      {
        title: "Bản Thiết Kế Đánh Cắp Dưới Mưa Sài Gòn",
        protagonist: {
          name: "Hạ Vy",
          role: "Kiến trúc sư trẻ vừa tự lập studio",
          personality: "Sắc sảo, tự trọng cao, mềm lòng với người chân thành",
          flaw: "Khó đặt niềm tin sau lần bị phản bội thời đại học",
        },
        worldSetting:
          "Đêm trước lễ đấu thầu dự án khách sạn ven sông, người chấm thầu chính lại là thiếu gia lạnh lùng mà bạn vừa đụng độ ở sảnh mưa.",
        goal: "Giành lại công bằng cho bản thiết kế và đối diện cảm xúc thật của bản thân.",
      },
    ],
  },
  cung_dau: {
    id: "cung_dau",
    name: "Cung đấu · Trọng sinh",
    shortName: "Cung đấu",
    subtitle: "Mưu sâu kế hiểm chốn hậu cung, một bước sai vạn kiếp bất phục",
    tint: "#f59e0b",
    tintRgb: "245, 158, 11",
    bgGlow: "rgba(245, 158, 11, 0.16)",
    isMain: true,
    defaultStats: [
      { key: "sinh_luc", label: "Sinh Lực", value: 85, max: 100, isKey: true },
      { key: "an_sung", label: "Ân Sủng", value: 50, max: 100, isKey: false },
      { key: "the_luc", label: "Thế Lực", value: 45, max: 100, isKey: false },
    ],
    defaultInventory: ["Trâm bạc thử độc", "Mật thư gia tộc giấu trong tay áo"],
    presetIdeas: [
      {
        title: "Lãnh Cung Mùa Tuyết Rơi",
        protagonist: {
          name: "Thẩm Chiêu Nghi",
          role: "Thứ nữ Tể tướng bị biếm vào lãnh cung",
          personality: "Thâm trầm, giỏi quan sát lòng người, biết nhẫn nhịn",
          flaw: "Không có hậu thuẫn trong cung, mọi bước đi đều bị tai mắt dõi theo",
        },
        worldSetting:
          "Hoàng thượng lâm bệnh giữa mùa đông, Thái hậu buông rèm nhiếp chính, còn kẻ từng hãm hại bạn đang chuẩn bị bước lên ngôi Hoàng hậu.",
        goal: "Thoát khỏi lãnh cung, lật ngược bản án năm xưa và nắm quyền sinh sát trong tay.",
      },
    ],
  },
  tham_tu: {
    id: "tham_tu",
    name: "Trinh thám · Phá án",
    shortName: "Trinh thám",
    subtitle: "Giải mã hiện trường kín, bóc trần lời nói dối tinh vi",
    tint: "#38bdf8",
    tintRgb: "56, 189, 248",
    bgGlow: "rgba(56, 189, 248, 0.16)",
    isMain: false,
    defaultStats: [
      { key: "sinh_luc", label: "Sinh Lực", value: 85, max: 100, isKey: true },
      { key: "tri_tue", label: "Trí Tuệ", value: 75, max: 100, isKey: false },
      { key: "manh_moi", label: "Manh Mối", value: 30, max: 100, isKey: false },
    ],
    defaultInventory: ["Sổ tay ghi chép hiện trường", "Kính lúp & găng tay vải"],
    presetIdeas: [
      {
        title: "Bữa Tiệc Cuối Cùng Trên Biệt Thự Đồi Thông",
        protagonist: {
          name: "Trần Hải Đăng",
          role: "Thám tử tư từng là điều tra viên hình sự",
          personality: "Lạnh đầu, sắc bén, không tin vào trùng hợp",
          flaw: "Bị ám ảnh bởi vụ án bỏ ngỏ 3 năm trước",
        },
        worldSetting:
          "Cơn bão cắt đứt đường đèo Đà Lạt đúng đêm tỷ phú bất động sản bị sát hại trong thư phòng khóa trái từ bên trong. Có 6 vị khách, ai cũng có động cơ.",
        goal: "Tìm ra hung thủ thực sự trước khi trời sáng và cơn bão tan.",
      },
    ],
  },
  vien_tuong: {
    id: "vien_tuong",
    name: "Viễn tưởng · Cyberpunk",
    shortName: "Viễn tưởng",
    subtitle: "Thành phố neon, ký ức số hóa và cuộc nổi dậy trước siêu tập đoàn",
    tint: "#8b5cf6",
    tintRgb: "139, 92, 246",
    bgGlow: "rgba(139, 92, 246, 0.16)",
    isMain: false,
    defaultStats: [
      { key: "sinh_luc", label: "Sinh Lực", value: 85, max: 100, isKey: true },
      { key: "cong_nghe", label: "Công Nghệ", value: 70, max: 100, isKey: false },
      { key: "nang_luong", label: "Năng Lượng", value: 80, max: 100, isKey: false },
    ],
    defaultInventory: ["Chip giải mã thần kinh đời cũ", "Áo khoác chống quét sinh trắc"],
    presetIdeas: [
      {
        title: "Ký Ức Chợ Đen Tân Sài Gòn 2099",
        protagonist: {
          name: "Kael Nguyễn",
          role: "Thợ sửa ký ức hoạt động ngầm ở tầng hạ lưu",
          personality: "Thực tế, phản xạ nhanh, bất cần nhưng có nguyên tắc riêng",
          flaw: "Mảnh ký ức của chính mình bị xóa mất 7 ngày quan trọng",
        },
        worldSetting:
          "Một khách hàng bí ẩn để lại con chip chứa dữ liệu tuyệt mật của Tập đoàn Helios trước khi biến mất giữa mưa axit.",
        goal: "Giải mã con chip, sống sót khỏi đội truy sát và tìm lại ký ức đã mất.",
      },
    ],
  },
  hau_tan_the: {
    id: "hau_tan_the",
    name: "Hậu tận thế · Sinh tồn",
    shortName: "Tận thế",
    subtitle: "Đổ nát hoang tàn, vật tư khan hiếm và ranh giới nhân tính",
    tint: "#f97316",
    tintRgb: "249, 115, 22",
    bgGlow: "rgba(249, 115, 22, 0.16)",
    isMain: false,
    defaultStats: [
      { key: "sinh_luc", label: "Sinh Lực", value: 80, max: 100, isKey: true },
      { key: "vat_tu", label: "Vật Tư", value: 55, max: 100, isKey: false },
      { key: "tinh_than", label: "Tinh Thần", value: 70, max: 100, isKey: false },
    ],
    defaultInventory: ["Dao sinh tồn", "2 chai nước sạch", "Máy bộ đàm nhiễu sóng"],
    presetIdeas: [
      {
        title: "Trạm Phát Sóng Phía Nam",
        protagonist: {
          name: "Hoàng Quân",
          role: "Cựu kỹ sư cứu hộ dẫn nhóm nhỏ băng qua vùng đỏ",
          personality: "Quyết đoán, tháo vát, luôn tính đường lui",
          flaw: "Ám ảnh cảm giác tội lỗi vì không cứu kịp đồng đội cũ",
        },
        worldSetting:
          "Ba năm sau đại dịch nấm bào tử, bộ đàm của bạn bắt được tín hiệu cầu cứu có tọa độ kho thuốc kháng sinh cách nơi trú ẩn 40km.",
        goal: "Đưa đồng đội đến trạm phát sóng an toàn và giữ vững lương tri giữa hoang tàn.",
      },
    ],
  },
  tu_do: {
    id: "tu_do",
    name: "Thế giới Tự do",
    shortName: "Tự do",
    subtitle: "Bất kỳ bối cảnh nào trí tưởng tượng của bạn vẽ nên",
    tint: "#06b6d4",
    tintRgb: "6, 182, 212",
    bgGlow: "rgba(6, 182, 212, 0.16)",
    isMain: false,
    defaultStats: [
      { key: "sinh_luc", label: "Sinh Lực", value: 85, max: 100, isKey: true },
      { key: "ky_nang", label: "Kỹ Năng", value: 65, max: 100, isKey: false },
      { key: "may_man", label: "May Mắn", value: 60, max: 100, isKey: false },
    ],
    defaultInventory: ["Vật kỷ niệm đặc biệt", "Bản đồ cũ"],
    presetIdeas: [
      {
        title: "Quán Cà Phê Giữa Hai Chiều Không Gian",
        protagonist: {
          name: "An Nhiên",
          role: "Chủ quán cà phê mở cửa từ 0 giờ đến 4 giờ sáng",
          personality: "Ấm áp, tinh tế, biết lắng nghe những câu chuyện lạ kỳ",
          flaw: "Hay dính vào rắc rối của khách hàng vì quá tò mò",
        },
        worldSetting:
          "Mỗi đêm, cánh cửa gỗ của quán đón những vị khách đến từ những thời đại khác nhau, họ trả tiền bằng một bí mật thay vì tiền mặt.",
        goal: "Khám phá bí ẩn nguồn gốc quán cà phê và giúp vị khách đêm nay thay đổi định mệnh.",
      },
    ],
  },
};

export const MAIN_GENRE_IDS: MainGenreId[] = [
  "kinh_di",
  "tu_tien",
  "ngon_tinh",
  "cung_dau",
];

export const ALL_GENRE_IDS: GenreId[] = [
  "kinh_di",
  "tu_tien",
  "ngon_tinh",
  "cung_dau",
  "tham_tu",
  "vien_tuong",
  "hau_tan_the",
  "tu_do",
];

export function getGenreConfig(genre: string): GenreConfig {
  if (genre in GENRES) {
    return GENRES[genre as GenreId];
  }
  return GENRES.tu_do;
}

export function cloneDefaultStats(genre: GenreId): StatItem[] {
  return getGenreConfig(genre).defaultStats.map((s) => ({ ...s }));
}
