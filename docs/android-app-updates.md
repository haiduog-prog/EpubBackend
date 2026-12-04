# Cập nhật app Android (sideload APK)

App Android được cài thẳng từ file APK, không qua Google Play. Backend phục vụ manifest bản mới nhất và file APK để app tự kiểm tra và cập nhật. Hai endpoint đều công khai (không cần đăng nhập) vì app phải kiểm tra bản mới trước khi đăng nhập.

## API

### GET /api/app-updates/android/latest

Query tùy chọn: `current_version_code` (số nguyên, versionCode của bản đang cài).

Trả về 404 `{"detail": "No Android release published"}` nếu chưa publish bản nào, và 503 nếu `latest.json` hỏng (lỗi được ghi vào log). Header `Cache-Control: no-cache`.

Các trường trả về:

| Trường | Ý nghĩa |
|---|---|
| `version_code`, `version_name` | Phiên bản mới nhất |
| `min_supported_code` | Bản thấp hơn mức này bị bắt buộc cập nhật (mặc định 0) |
| `file`, `sha256`, `size` | Tên file APK, hash SHA-256 (hex) và kích thước byte |
| `changelog`, `released_at` | Ghi chú phát hành (mặc định rỗng) và thời điểm UTC (có thể null) |
| `apk_url` | Đường dẫn TƯƠNG ĐỐI, dạng `/api/app-updates/android/download/<file>`. Client tự ghép với base URL của API |
| `update_available` | `version_code > current_version_code`. Null nếu không gửi `current_version_code` |
| `force_update` | `current_version_code < min_supported_code`. Null nếu không gửi `current_version_code` |

Khi `force_update` là true, app nên chặn sử dụng cho tới khi cập nhật xong. Khi chỉ `update_available` là true, app có thể cho người dùng bỏ qua.

### GET /api/app-updates/android/download/{filename}

Trả file APK (`application/vnd.android.package-archive`), hỗ trợ cả HEAD. Tên file phải khớp `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.apk$` và nằm trong thư mục releases, nếu không trả 404. Tên file có version nên được cache dài hạn (`immutable`). Các APK cũ còn trong thư mục vẫn tải được.

## Quy trình phát hành từ Windows

1. Build APK đã ký (release) ra `app-release.apk`.
2. Copy lên VPS vào thư mục repo:

   ```
   scp app-release.apk user@vps:/path/repo/
   ```

3. Chạy script publish trên VPS:

   ```
   ssh user@vps "cd /path/repo && python3 scripts/publish_android_release.py app-release.apk --version-code 42 --version-name 1.5.0 --changelog 'Sửa lỗi đồng bộ'"
   ```

Script kiểm tra file là APK (ZIP), copy thành `app-<version_name>-<version_code>.apk`, tính sha256 và size, rồi ghi `latest.json` một cách nguyên tử. Các tùy chọn khác: `--min-supported-code N` (mặc định giữ giá trị của bản trước, hoặc 0), `--changelog-file path`, `--keep N` (giữ N APK mới nhất, mặc định 3; chỉ xóa file đúng mẫu `app-*-<code>.apk`), `--releases-dir`, và `--force` để cho phép version_code thấp hơn hoặc bằng bản hiện tại (rollback). Không có `--force` thì script từ chối và thoát với mã 1.

## Lưu ý

- Luôn ký bằng cùng một keystore, nếu không Android từ chối cài đè.
- `versionCode` phải tăng dần qua mỗi bản phát hành.
- Thư mục releases mặc định là `<LOCAL_STORAGE_ROOT>/releases/android`, đổi bằng biến môi trường `ANDROID_RELEASES_DIR`. Script publish mặc định ghi vào `<repo>/storage/releases/android`, chính là thư mục `./storage` được mount vào container tại `/app/storage`. Nếu đặt `ANDROID_RELEASES_DIR` khác, truyền cùng đường dẫn (phía host) cho `--releases-dir`.
- `Caddyfile.rpg` đã mở sẵn `/api/app-updates/*`. `Caddyfile.vps` proxy toàn bộ nên không cần sửa.

## Checklist phía Android

- Khai báo quyền `REQUEST_INSTALL_PACKAGES` trong manifest và hướng người dùng bật "cài app không rõ nguồn" cho app nếu cần.
- Cấu hình `FileProvider` để chia sẻ file APK đã tải cho trình cài đặt hệ thống.
- Tải APK vào thư mục cache riêng của app, tính SHA-256 và so với trường `sha256`; chỉ cài khi khớp. Có thể kiểm thêm `size`.
- Ghép `apk_url` với base URL của API trước khi tải.
