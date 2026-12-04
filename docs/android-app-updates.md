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

Trang dùng đăng nhập Supabase sẵn có của app, kèm danh sách được phép. Khuyến nghị dùng `RELEASE_ADMIN_USER_IDS` (UUID người dùng Supabase, phân tách bằng dấu phẩy, không phân biệt hoa thường) trong `.env.vps`:

```
RELEASE_ADMIN_USER_IDS=00000000-0000-0000-0000-000000000000
RELEASE_ADMIN_EMAILS=you@example.com   # tùy chọn, dùng thêm hoặc dùng riêng
```

Quy tắc: nếu `RELEASE_ADMIN_USER_IDS` được đặt thì `sub` của token BẮT BUỘC nằm trong đó (và nếu `RELEASE_ADMIN_EMAILS` cũng đặt thì email phải khớp nữa). Chỉ đặt `RELEASE_ADMIN_EMAILS` thì kiểm tra theo email. Không đặt biến nào thì API quản trị trả 503, chưa ai được phát hành. Token ẩn danh (`is_anonymous`) và token không có email (ví dụ đăng nhập bằng số điện thoại, khi dùng danh sách email) bị từ chối 403.

Lấy user id: đăng nhập rồi mở `/admin/android-releases` một lần, user id hiện dưới email kèm nút "Sao chép" (trang chỉ hiện khi tài khoản đã qua được kiểm tra, nên lần đầu có thể tạm dùng email, hoặc lấy ở Supabase dashboard, mục Authentication, Users). Sau đó đặt vào `RELEASE_ADMIN_USER_IDS`.

Vì sao nên dùng user id: email có thể bị người khác đăng ký trước nếu Supabase không bắt xác nhận email, còn user id thì không giả được. Bản thân claim `email_verified` trong `user_metadata` do người dùng sửa được nên server không dựa vào nó.

Phiên đăng nhập Supabase dùng chung giữa `/reader`, `/rpg` và trang quản trị trên cùng origin, nên một lỗ hổng XSS ở các trang đó có thể phát hành APK. Hãy giữ các trang này sạch. Bật MFA là tùy chọn, ngoài phạm vi tài liệu này. Trang quản trị nạp `supabase-js` đã ghim phiên bản kèm SRI và CSP chỉ cho phép đúng URL đó.

Sau khi đổi `.env.vps`, chạy lại `deploy.sh`. Nếu `Caddyfile.rpg` thay đổi (đã thêm `/admin/android-releases`), restart caddy.

- Đăng nhập tại `/login` bằng tài khoản trong danh sách, rồi mở `/admin/android-releases`. Chưa đăng nhập thì trang tự chuyển sang `/login`; tài khoản không nằm trong danh sách thì thấy thông báo 403. Khi server từ chối token (401) trang tự đăng xuất cục bộ trước khi hiện link đăng nhập lại.
- API: `GET` và `POST /api/app-updates/admin/android/releases` (multipart: `apk`, `version_code`, `version_name`, `min_supported_code`, `changelog`, `force`), cùng `GET /api/app-updates/admin/me` (trả `email`, `user_id`). Gửi `Authorization: Bearer <access token Supabase>` (không nhận token qua query string). Quyền được kiểm tra trước khi đọc body. Môi trường local tắt auth (`AUTH_REQUIRED=false`) cho phép sẵn.
- Để trống versionCode và versionName thì server tự đọc từ APK. Nếu nhập mà khác APK, server trả 400.
- Hạ version (version_code thấp hơn hoặc bằng bản hiện tại) cần bật "Cho phép hạ version". "Rollback" kiểu này chỉ có tác dụng với máy chưa cập nhật: Android từ chối hạ versionCode, máy đã lên code cao hơn vẫn thấy `update_available=false`. Cách sửa thật là phát hành bản có versionCode cao hơn. Rollback (force) chỉ ảnh hưởng kênh `latest.json`; client F-Droid vẫn gợi ý bản có versionCode cao nhất trong repo.
- Phát hành lại cùng versionCode và versionName nhưng nội dung APK khác bị từ chối (file được phục vụ với `immutable`); hãy tăng versionCode. Nội dung giống hệt thì chấp nhận và chỉ ghi lại manifest.
- `ANDROID_PACKAGE_NAME`: nếu đặt, chỉ nhận APK có đúng package này (CLI: `--package`, mặc định lấy từ biến này). Package đọc được sẽ ghi vào `latest.json` và trả ở trường `package`. BẮT BUỘC khi dùng F-Droid: chưa đặt thì APK không được chép sang F-Droid (API trả `fdroid_queued=false` kèm `fdroid_skipped`, CLI in cảnh báo).
- `version_code` tối đa 2.100.000.000, `version_name` tối đa 100 ký tự (tên file chỉ giữ 64 ký tự đã làm sạch).
- Giới hạn dung lượng bằng biến `ANDROID_RELEASE_MAX_MB` (mặc định 300). Vượt giới hạn trả 413. Request POST không có `Content-Length` (chunked) bị từ chối với 411. Caddy (`Caddyfile.rpg`, `Caddyfile.vps`) có `request_body { max_size 512MB }` cho `/api/app-updates/admin/*`; nếu nâng `ANDROID_RELEASE_MAX_MB` quá mức này thì nâng cả `max_size`.
- Publish dùng khóa file `.publish.lock` trong thư mục releases (flock trên Linux) nên web và CLI không ghi đè nhau. File tạm `upload-*.tmp` cũ hơn 1 giờ được dọn ở lần publish sau.

## Lưu ý

- Luôn ký bằng cùng một keystore, nếu không Android từ chối cài đè.
- `versionCode` phải tăng dần qua mỗi bản phát hành.
- Thư mục releases mặc định là `<LOCAL_STORAGE_ROOT>/releases/android`, đổi bằng biến môi trường `ANDROID_RELEASES_DIR`. Script publish mặc định ghi vào `<repo>/storage/releases/android`, chính là thư mục `./storage` được mount vào container tại `/app/storage`. Nếu đặt `ANDROID_RELEASES_DIR` khác, truyền cùng đường dẫn (phía host) cho `--releases-dir`.
- `Caddyfile.rpg` đã mở sẵn `/api/app-updates/*`. `Caddyfile.vps` proxy toàn bộ nên không cần sửa.
- Phát hành xong, APK còn được chép sang repo F-Droid tự host (nếu đã cài, xem [fdroid-repo.md](fdroid-repo.md)). Script publish dùng `--fdroid-incoming` (mặc định biến `FDROID_INCOMING_DIR`, hoặc `<repo>/fdroid/incoming` nếu thư mục này tồn tại).

## Checklist phía Android

- Khai báo quyền `REQUEST_INSTALL_PACKAGES` trong manifest và hướng người dùng bật "cài app không rõ nguồn" cho app nếu cần.
- Cấu hình `FileProvider` để chia sẻ file APK đã tải cho trình cài đặt hệ thống.
- Tải APK vào thư mục cache riêng của app, tính SHA-256 và so với trường `sha256`; chỉ cài khi khớp. Có thể kiểm thêm `size`.
- Trước khi mở trình cài đặt, kiểm chứng chứng chỉ ký của APK đã tải (`PackageManager.getPackageArchiveInfo` với `GET_SIGNING_CERTIFICATES`) khớp với app đang cài. SHA-256 từ server không thay thế bước này.
- Ghép `apk_url` với base URL của API trước khi tải.
