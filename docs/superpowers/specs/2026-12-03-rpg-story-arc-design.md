# RPG: truyện có độ dài, có cao trào, có hồi kết

Ngày: 2026-12-03. Phạm vi: `app/modules/rpg/`, `web/rpg/src/`, `alembic/versions/`, `tests/test_rpg_module.py`.

## 1. Vì sao làm

Người chơi phàn nàn ba điều: truyện dài dòng, không có hồi kết, ít tình huống cao trào. Thêm vào đó, giới hạn 50 lượt mỗi 24 giờ (`RPG_DAILY_TURN_LIMIT`) thường chặn người chơi khi truyện còn dở.

Nguyên nhân tìm được trong code hiện tại:

- **AI không biết truyện đang ở đâu và còn bao xa.** `build_system_instruction` và `build_turn_user_input` (`app/modules/rpg/infrastructure/gemini_engine.py`) chỉ đưa vào ký ức tóm tắt và 6 lượt gần nhất. Không có khái niệm hồi, không có tổng số lượt. Prompt chỉ nói thắng "sau nhiều lượt kịch tính", còn `RPG_MIN_TURNS_FOR_VICTORY=8` chỉ chặn thắng quá sớm. Không có gì đẩy truyện về phía kết.
- **Prompt đòi nhất quán và văn hay, không đòi kịch tính.** Không có luật nào buộc biến cố, đảo chiều hay áp lực từ phe đối địch.
- **Mỗi lượt dài.** Chế độ `medium` viết 220–320 chữ.
- **Quota tính theo ngày cho mọi truyện.** Truyện không tự kết, nên người chơi tiêu hết lượt mà vẫn không thấy đoạn kết.

## 2. Mục tiêu, không làm, phản mục tiêu

**Mục tiêu**
- Khi bắt đầu truyện, người chơi chọn độ dài: Ngắn (15 lượt), Vừa (30), Dài (50).
- Mỗi truyện có dàn ý kín (phản diện, xung đột, các nút thắt, hướng kết) sinh lúc mở truyện và lưu trên server. Người chơi không thấy dàn ý.
- Server làm "đạo diễn": tính hồi hiện tại và giao nhiệm vụ nhịp truyện cho AI ở từng lượt mốc.
- Truyện luôn kết trong ngân sách lượt đã chọn, chênh tối đa một lượt dự phòng.
- Mỗi lượt ngắn hơn và phải có ít nhất một thay đổi thật.
- Truyện đang dở luôn chơi được tới kết, không bị quota ngày chặn giữa chừng (vẫn có trần cứng chống lạm dụng).

**Không làm (đợt này)**
- Truyện nhiều phần kéo qua nhiều ngày, hoặc "chơi tiếp sau khi kết".
- Cho người chơi xem hay sửa dàn ý.
- Viết tay dàn ý cho từng truyện mẫu trong `seed_stories.json`.
- Đổi nhà cung cấp AI hay cơ chế fallback Gemini/DeepSeek.

**Phản mục tiêu** (code chạy đúng nhưng vẫn coi là hỏng)
- Kết truyện cụt: lượt cuối chỉ tuyên bố "bạn đã thắng" mà không giải quyết xung đột chính của dàn ý.
- Cao trào lộ liễu như đọc kịch bản. Lời dẫn không được nhắc "hồi 2", "nút thắt", "lượt mốc".
- Dàn ý lọt ra phía người chơi: qua API, Sổ tay, ký ức hoặc 3 lựa chọn.
- Mở truyện mẫu bị lỗi chỉ vì AI sinh dàn ý thất bại.
- Phiên chơi cũ (tạo trước thay đổi này) bị hỏng hoặc bị ép kết ngay.

## 3. Ràng buộc

- Python 3.11+, SQLAlchemy 2.0, Alembic. Migration mới nối sau head hiện tại `h6c7d8e9f0a1`, có `downgrade`.
- Production RPG trên VPS dùng SQLite (`docker-compose.vps.yml`), nên migration phải chạy được trên SQLite (`batch_alter_table` nếu cần) và Postgres.
- Prompt dùng chung cho Gemini và DeepSeek (`_call_json`). Schema JSON phải hợp lệ với cả hai.
- Ngân sách thời gian mỗi nhà cung cấp là 40s (`PROVIDER_BUDGET_SEC`), client chờ 90s.
- `tests/test_module_boundaries.py` phải xanh.
- Không hardcode tên nhân vật hay thuật ngữ của một truyện cụ thể vào code dùng chung.
- Thay đổi chạm migration nên phải qua subagent `reviewer` trước khi commit.

## 4. Các cách đã cân nhắc

| Cách | Mô tả | Đánh đổi |
|---|---|---|
| A. Chỉ sửa prompt | Báo AI "lượt 12/30, hồi 2" | Rẻ, không migration; AI có thể lờ đi, không đảm bảo có kết |
| B. Server đạo diễn | Server tính hồi, giao nhiệm vụ ở lượt mốc, ép kết ở lượt cuối | Đảm bảo có kết và cao trào đúng lúc; kết có thể rời rạc vì không có gì cài cắm từ đầu |
| **C. B + dàn ý cốt truyện** | Như B, cộng dàn ý kín sinh lúc mở truyện, mỗi nhiệm vụ mốc bám dàn ý | Kết gắn với những gì đã cài cắm; tốn thêm một lệnh gọi AI khi mở truyện mẫu |

**Người dùng chọn C.** Độ dài do người chơi tự chọn, cũng là người dùng chọn.

## 5. Thiết kế

### 5.1 Dữ liệu

Migration mới, thêm vào `rpg_play_sessions`:

| Cột | Kiểu | Ý nghĩa |
|---|---|---|
| `target_turns` | Integer, nullable | Ngân sách lượt: 15/30/50. `NULL` là phiên cũ (xem 5.7) |
| `story_outline` | Text, nullable | JSON dàn ý (5.2). `NULL` khi không có dàn ý: phiên cũ, hoặc sinh dàn ý thất bại |

Trên schemas:
- `PlaySessionInternal` thêm `targetTurns: int | None` và `storyOutline: StoryOutline | None`.
- `PlaySessionPublicDTO` chỉ thêm `targetTurns: int` (giá trị hiệu lực, không bao giờ `None`) và `act: int` (1–4).
- `to_public_session` loại `storyOutline`, giống cách đang loại `worldPrompt`.
- Thêm `StoryLength = Literal["short", "medium", "long"]` và bảng ánh xạ `{"short": 15, "medium": 30, "long": 50}` trong domain.
- `StartTemplateRequest` và `StartCustomRequest` thêm `storyLength: StoryLength = "medium"`.

### 5.2 Dàn ý (`StoryOutline`)

```json
{
  "centralConflict": "xung đột chính, 1–2 câu",
  "antagonist": "phe/nhân vật đối địch và động cơ",
  "beats": [
    {"key": "inciting", "summary": "biến cố mở màn, cài cắm gì"},
    {"key": "midpoint", "summary": "đảo chiều giữa truyện"},
    {"key": "dark_moment", "summary": "lúc tưởng thua, mất gì"},
    {"key": "climax", "summary": "trận/đối đầu quyết định"}
  ],
  "victoryEnding": "kết thắng trông như thế nào",
  "tragicEnding": "kết bi kịch trông như thế nào",
  "plantedClues": ["2–4 chi tiết cài sớm để trả ở cao trào"]
}
```

Bốn `key` cố định. Pydantic validate và cắt độ dài từng trường (khoảng 400 ký tự mỗi `summary`) để prompt không phình.

Sinh dàn ý:
- **Truyện tự tạo:** mở rộng `CUSTOM_OPENING_JSON_SCHEMA` và prompt trong `generate_custom_story_opening` để trả thêm `storyOutline` trong cùng một lệnh gọi. Dàn ý phải khớp `goal` người chơi nhập và `worldSecretsPrompt`.
  - `storyOutline` **không bắt buộc** trong schema. Thiếu hoặc sai cấu trúc thì bỏ đi (`NULL`); chương mở đầu vẫn thành công.
  - Giữ chung một lệnh gọi để mở truyện không chậm gấp đôi. Đầu ra dài thêm khoảng 300 chữ, vẫn trong ngân sách 40s.
- **Truyện mẫu:** `start_from_template` gọi hàm mới `generate_story_outline(template, target_turns)`. Đầu vào: `worldPrompt`, nhân vật chính, `synopsis`, `openingScene`.
  - Ngân sách riêng **20s, chỉ gọi nhà cung cấp chính, không fallback**: thiếu dàn ý thì vẫn chơi được, nên không đáng để người chơi chờ thêm.
  - Lỗi hoặc quá thời gian: mở truyện vẫn thành công với `story_outline = NULL`, ghi log cảnh báo (phản mục tiêu ở mục 2).
  - Hàm `start_from_template` hiện là sync nên phải chuyển sang `async`; route trong `api.py` cập nhật theo.
  - Client: timeout của request mở truyện mẫu trong `web/rpg/src/lib/api.ts` nâng từ 15s lên 45s.
- Lệnh gọi sinh dàn ý không tính vào quota lượt.
- Đọc dàn ý từ DB bị lỗi parse: coi như không có dàn ý, lượt vẫn chạy.

### 5.3 Đạo diễn: module thuần `app/modules/rpg/domain/story_arc.py`

Không I/O, test được độc lập.

- `act_for(turn, target) -> int`, chia theo tỉ lệ `turn/target`:
  - hồi 1 (dựng truyện): ≤ 25%
  - hồi 2 (leo thang): ≤ 60%
  - hồi 3 (khủng hoảng): ≤ 85%
  - hồi 4 (cao trào và kết): phần còn lại
- `beat_turns(target) -> dict[key, int]`: lượt mốc làm tròn từ tỉ lệ:
  - `inciting` 0.25
  - `midpoint` 0.5
  - `dark_moment` 0.75
  - `climax` 0.9

  Với truyện 15 lượt ra 4/8/11/14; truyện 30 lượt ra 8/15/23/27; truyện 50 lượt ra 13/25/38/45. Các mốc phải khác nhau và đều nhỏ hơn `target`.
- `directive_for(turn, target, outline) -> str`: chỉ thị tiếng Việt cho lượt sắp viết.
  - Lượt mốc: chỉ thị bắt buộc kèm `summary` tương ứng từ dàn ý, hoặc chỉ thị chung nếu không có dàn ý.
  - Lượt thường: chỉ thị theo hồi, ví dụ hồi 2 "tăng áp lực, phe đối địch chủ động ra tay".
  - Lượt `target - 1`: "chuẩn bị kết, khép các tuyến phụ".
  - Lượt `target`: chỉ thị kết bắt buộc (5.4).
- `effective_target(target_turns, turn_count) -> int` cho phiên cũ (5.7).

### 5.4 Ép kết

Cách ép là **schema JSON theo từng giai đoạn**, không gọi lại AI trong cùng request. Lý do: mỗi lệnh gọi có thể mất tới khoảng 80s nếu tính cả nhà cung cấp dự phòng, trong khi client chỉ chờ 90s, nên gọi lại thì lượt kết dễ bị lỗi timeout.

`TURN_OUTPUT_JSON_SCHEMA` được sinh theo lượt, giới hạn `enum` của `gameStatus`:

| Lượt sắp viết | `gameStatus` được phép |
|---|---|
| trước mốc `climax` | `ongoing`, `bad_ending` |
| từ mốc `climax` tới `target - 1` | `ongoing`, `victory`, `bad_ending` |
| `target` và `target + 1` | `victory`, `bad_ending` |

Gemini tuân schema nên gần như không thể trả sai. DeepSeek chỉ ở chế độ JSON, nên server vẫn kiểm tra lại sau khi nhận kết quả:

- **Thắng quá sớm** (trước mốc `climax`): giữ cách xử lý hiện tại, tức hạ về `ongoing` và bù lựa chọn. Prompt cũng ghi rõ "không được kết thắng trước lượt X". Đây là trường hợp hiếm khi dùng DeepSeek; chấp nhận.
- **`bad_ending` khi chỉ số sinh tử về 0:** vẫn được phép bất cứ lúc nào.
- **Lượt `target`:** prompt bắt buộc viết đoạn kết trọn vẹn, giải quyết `centralConflict`, dùng `victoryEnding` hoặc `tragicEnding` tùy diễn biến và chỉ số; `choices` rỗng. Nếu vẫn nhận được `ongoing` (chỉ có thể với DeepSeek), lượt đó lưu như lượt thường có 3 lựa chọn, và người chơi được **một lượt dự phòng** `target + 1` với cùng chỉ thị kết và cùng schema.
- **Lượt `target + 1` vẫn `ongoing`:** server tự đặt trạng thái: `victory` nếu chỉ số sinh tử > 30% max, ngược lại `bad_ending`. Ghi log cảnh báo kèm `session_id`. Đoạn văn khi đó có thể cụt; chấp nhận vì cần hai lần liền DeepSeek bỏ qua chỉ thị.
- **Thay `RPG_MIN_TURNS_FOR_VICTORY`:** dùng mốc `climax`, xóa biến môi trường.
- **`apply_turn_state_update`:** nhận thêm `target_turns`, bỏ tham số `min_turns_for_victory`. Test ở `tests/test_rpg_module.py:167` sửa theo.
- **Đánh số lượt:** giữ như code hiện tại, chương mở đầu là lượt 1. Truyện "15 lượt" nghĩa là 14 lần người chơi chọn.
- **Làm tròn lượt mốc:** làm tròn nửa lên (`floor(x + 0.5)`), không dùng `round` mặc định của Python.

### 5.5 Prompt

Trong `build_system_instruction`:
- Thêm nguyên tắc "NHỊP TRUYỆN": mỗi lượt phải có ít nhất một trong các điều sau, và không được có hai lượt liền chỉ để miêu tả hay đi lại:
  - thông tin mới
  - nguy hiểm mới
  - cái giá phải trả
  - quan hệ NPC đổi chiều
- Thêm luật không phá vỡ thế giới truyện: lời dẫn không nhắc tới hồi, lượt, mốc hay dàn ý.
- Độ dài mỗi lượt:
  - `medium`: 3 đoạn, 150–220 chữ (đang là 220–320)
  - `brief`: 2 đoạn, 80–120 chữ (đang là 90–140)
- Ký ức nén:
  - `medium`: 250–350 chữ (đang là 300–400)
  - `brief`: giữ 200–300 chữ

Trong `build_turn_user_input`:
- Thêm khối mới "=== DÀN Ý KÍN (CHỈ AI BIẾT) ===" nếu có dàn ý. Khối này nhắc lại luật như khối bí mật thế giới: không chép vào ký ức, không lộ trong lựa chọn.
- Thêm khối "=== NHIỆM VỤ ĐẠO DIỄN CHO LƯỢT N/target (hồi X) ===" lấy từ `directive_for`.

Riêng hai prompt sinh dàn ý (5.2) không bị đổi định dạng ký ức 4 mục.

### 5.6 Quota

- `RPG_DAILY_TURN_LIMIT` (mặc định 50) là **giới hạn mềm**:
  - Đã dùng đủ thì không cho mở truyện mới.
  - Lượt trong truyện đang `ongoing` vẫn chơi được.
- Thêm `RPG_DAILY_TURN_HARD_LIMIT`, mặc định gấp đôi giới hạn mềm (100). Chạm mức này thì chặn mọi lượt, kể cả truyện đang dở, với thông báo riêng. Lý do: một người có thể mở 15 truyện dài trước khi chạm giới hạn mềm rồi chơi 750 lượt trong một ngày. (Quyết định của tôi.)
- `RPG_DAILY_SESSION_LIMIT` giữ nguyên.
- `docker-compose.vps.yml` thêm `RPG_DAILY_TURN_HARD_LIMIT: ${RPG_DAILY_TURN_HARD_LIMIT:-0}` (mặc định trong code). Trên VPS người dùng chốt bỏ hết giới hạn (dùng cá nhân): `RPG_DAILY_TURN_LIMIT`, `RPG_DAILY_SESSION_LIMIT`, `RPG_DAILY_TURN_HARD_LIMIT` mặc định 0 = không giới hạn và bỏ `RPG_MIN_TURNS_FOR_VICTORY`.

### 5.7 Phiên cũ

`target_turns IS NULL`: `effective_target = max(30, turn_count + 10)`. Giá trị này tính lần đầu khi chơi lượt mới, rồi ghi vào cột để không trôi theo mỗi lượt. Dàn ý vẫn `NULL`, đạo diễn dùng chỉ thị chung. Phiên cũ có thêm ít nhất 10 lượt để đi tới kết, không bị ép kết ngay.

### 5.8 Giao diện (`web/rpg/src`)

- `lib/types.ts`: thêm `StoryLength` và các trường `targetTurns`, `act` vào kiểu phiên chơi.
- **Chọn độ dài:** ba nút Ngắn · Vừa · Dài, ghi kèm số lượt, mặc định Vừa. Đặt ở:
  - `CreatePage.tsx` (truyện tự tạo)
  - `StoryDetailSheet.tsx` (bắt đầu từ truyện mẫu)
- **Tiến độ:** `ReaderClient.tsx` hiển thị "Lượt 12/30" và một thanh tiến độ mảnh. Không hiện tên hồi để giữ bất ngờ. `LibraryPage.tsx` hiển thị "12/30" trên thẻ truyện đang chơi.
  - Ở lượt dự phòng, hiển thị dừng ở "30/30", không bao giờ hiện "31/30".
  - Phiên cũ hiển thị `targetTurns` hiệu lực, kể cả trước khi giá trị được ghi vào DB.
- **Chờ lâu hơn:** mở truyện mẫu giờ gọi AI nên mất khoảng 5–15s. Nút bắt đầu cần trạng thái đang tải ("Đang dựng cốt truyện…").
- Theo `.claude/rules/web-design.md` và phong cách component sẵn có. Không thêm thư viện.

### 5.9 Test

- **`story_arc`:**
  - `act_for` tại các biên
  - `beat_turns` cho 15/30/50: khác nhau, tăng dần, nhỏ hơn `target`
  - `directive_for` có hoặc không có dàn ý
  - `effective_target`
- **`apply_turn_state_update`:**
  - chặn `victory` trước mốc `climax`
  - nhận `victory` ở lượt cuối
  - tự đặt trạng thái ở `target + 1`
  - `bad_ending` sớm vẫn được
- **Service, dùng AI giả:**
  - mở truyện mẫu thành công khi sinh dàn ý lỗi
  - lượt cuối AI trả `ongoing` thì gọi lại đúng một lần
  - quota mềm chặn mở truyện mới nhưng không chặn lượt; quota cứng chặn lượt
- **API:** `storyOutline` không xuất hiện trong mọi response session và turn.
- **Migration:** upgrade rồi downgrade về `h6c7d8e9f0a1` trên SQLite, giống test migration đang có.
- Chạy theo quy tắc cô lập của `CLAUDE.md` / `AGENTS.md`: tắt server, chạy trên bản sao sạch, `DATABASE_URL` riêng.

## 6. Người dùng đã quyết

- Độ dài truyện do người chơi tự chọn khi bắt đầu.
- Cách C: server đạo diễn cộng dàn ý cốt truyện.
- Bớt dài dòng và đổi quota: tôi đề xuất, người dùng đồng ý khi chọn C. Cần xác nhận lại hai con số cụ thể: 150–220 chữ cho `medium`. Trần cứng trên VPS: người dùng chốt 50.

## 7. Quyết định của tôi (người dùng có thể đổi)

- Số lượt: 15/30/50; tỉ lệ chia hồi và lượt mốc như 5.3.
- Ép kết bằng schema theo giai đoạn, không gọi lại AI trong cùng request. Cho một lượt dự phòng, rồi server tự đặt trạng thái theo ngưỡng 30% chỉ số sinh tử.
- Dàn ý truyện mẫu: ngân sách 20s, không fallback. Timeout client khi mở truyện mẫu là 45s.
- Giới hạn mềm cũng áp cho truyện mẫu (hiện chỉ truyện tự tạo kiểm tra quota lượt).
- Bỏ `RPG_MIN_TURNS_FOR_VICTORY`, thay bằng mốc `climax`.
- Trần cứng `RPG_DAILY_TURN_HARD_LIMIT` = 2× giới hạn mềm.
- Phiên cũ: `max(30, turn_count + 10)`.
- Không hiện tên hồi cho người chơi, chỉ hiện "lượt x/y".

## 8. Để người làm tự quyết

- Câu chữ tiếng Việt cụ thể của các chỉ thị đạo diễn và luật nhịp truyện.
- Tên hàm và chia file bên trong `infrastructure/`. Prompt sinh dàn ý có thể đặt cạnh `generate_custom_story_opening`.
- Giao diện chi tiết của nút chọn độ dài và thanh tiến độ, trong khuôn khổ 5.8.
- Có tách migration thành hai file hay không (nên giữ một).
