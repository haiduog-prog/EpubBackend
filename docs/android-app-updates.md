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
| `package` | applicationId đọc từ APK (có thể null) |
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
   ssh user@vps "cd /path/repo && python3 scripts/publish_android_release.py app-release.apk --changelog 'Sửa lỗi đồng bộ'"
   ```

`--version-code` và `--version-name` là tùy chọn: để trống thì script tự đọc từ `AndroidManifest.xml` trong APK. Nếu truyền mà khác giá trị trong APK, script từ chối. Nếu không đọc được và không truyền, script báo lỗi. Script kiểm tra file là APK (ZIP), copy thành `app-<version_name>-<version_code>.apk`, tính sha256 và size, rồi ghi `latest.json` một cách nguyên tử. Các tùy chọn khác: `--min-supported-code N` (mặc định giữ giá trị của bản trước, hoặc 0), `--changelog-file path`, `--keep N` (giữ N APK mới nhất, mặc định 3; chỉ xóa file đúng mẫu `app-*-<code>.apk`), `--releases-dir`, và `--force` để cho phép version_code thấp hơn hoặc bằng bản hiện tại (rollback). Không có `--force` thì script từ chối và thoát với mã 1.

## Trang quản trị

Trang web để tải APK lên và phát hành, không cần SSH: `https://<domain>/admin/android-releases`. Trang hiện bản đang phát hành, form tải lên (có thanh tiến độ) và danh sách các bản đã phát hành.

Bật bằng cách đặt token trong `.env.vps` (tối thiểu 24 ký tự; rỗng hoặc ngắn hơn thì API quản trị trả 503). Token phải sinh bằng `secrets.token_urlsafe(32)`, không tự đặt:

```
python -c "import secrets; print(secrets.token_urlsafe(32))"
APP_RELEASE_ADMIN_TOKEN=<token vừa tạo>
```

Sau khi đổi `.env.vps`, chạy lại `deploy.sh`. Nếu `Caddyfile.rpg` thay đổi (đã thêm `/admin/android-releases`), restart caddy.

- Nhập token vào ô "Mã quản trị" rồi bấm "Lưu". Token chỉ lưu trong `sessionStorage` của tab và gửi qua header `X-Admin-Token`.
- API: `GET` và `POST /api/app-updates/admin/android/releases` (multipart: `apk`, `version_code`, `version_name`, `min_supported_code`, `changelog`, `force`). Token được kiểm tra trước khi đọc body.
- Để trống versionCode và versionName thì server tự đọc từ APK. Nếu nhập mà khác APK, server trả 400.
- Hạ version (version_code thấp hơn hoặc bằng bản hiện tại) cần bật "Cho phép hạ version". "Rollback" kiểu này chỉ có tác dụng với máy chưa cập nhật: Android từ chối hạ versionCode, máy đã lên code cao hơn vẫn thấy `update_available=false`. Cách sửa thật là phát hành bản có versionCode cao hơn.
- Phát hành lại cùng versionCode và versionName nhưng nội dung APK khác bị từ chối (file được phục vụ với `immutable`); hãy tăng versionCode. Nội dung giống hệt thì chấp nhận và chỉ ghi lại manifest.
- `ANDROID_PACKAGE_NAME` (tùy chọn): nếu đặt, chỉ nhận APK có đúng package này (CLI: `--package`, mặc định lấy từ biến này). Package đọc được sẽ ghi vào `latest.json` và trả ở trường `package`.
- `version_code` tối đa 2.100.000.000, `version_name` tối đa 100 ký tự (tên file chỉ giữ 64 ký tự đã làm sạch).
- Giới hạn dung lượng bằng biến `ANDROID_RELEASE_MAX_MB` (mặc định 300). Vượt giới hạn trả 413. Request POST không có `Content-Length` (chunked) bị từ chối với 411. Caddy (`Caddyfile.rpg`, `Caddyfile.vps`) có `request_body { max_size 512MB }` cho `/api/app-updates/admin/*`; nếu nâng `ANDROID_RELEASE_MAX_MB` quá mức này thì nâng cả `max_size`.
- Publish dùng khóa file `.publish.lock` trong thư mục releases (flock trên Linux) nên web và CLI không ghi đè nhau. File tạm `upload-*.tmp` cũ hơn 1 giờ được dọn ở lần publish sau.

## Lưu ý

- Luôn ký bằng cùng một keystore, nếu không Android từ chối cài đè.
- `versionCode` phải tăng dần qua mỗi bản phát hành.
- Thư mục releases mặc định là `<LOCAL_STORAGE_ROOT>/releases/android`, đổi bằng biến môi trường `ANDROID_RELEASES_DIR`. Script publish mặc định ghi vào `<repo>/storage/releases/android`, chính là thư mục `./storage` được mount vào container tại `/app/storage`. Nếu đặt `ANDROID_RELEASES_DIR` khác, truyền cùng đường dẫn (phía host) cho `--releases-dir`.
- `Caddyfile.rpg` đã mở sẵn `/api/app-updates/*`. `Caddyfile.vps` proxy toàn bộ nên không cần sửa.

## Checklist phía Android

- Khai báo quyền `REQUEST_INSTALL_PACKAGES` trong manifest và hướng người dùng bật "cài app không rõ nguồn" cho app nếu cần.
- Cấu hình `FileProvider` để chia sẻ file APK đã tải cho trình cài đặt hệ thống.
- Tải APK vào thư mục cache riêng của app, tính SHA-256 và so với trường `sha256`; chỉ cài khi khớp. Có thể kiểm thêm `size`.
- Trước khi mở trình cài đặt, kiểm chứng chứng chỉ ký của APK đã tải (`PackageManager.getPackageArchiveInfo` với `GET_SIGNING_CERTIFICATES`) khớp với app đang cài. SHA-256 từ server không thay thế bước này.
- Ghép `apk_url` với base URL của API trước khi tải.
