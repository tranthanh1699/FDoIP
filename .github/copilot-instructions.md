# GitHub Copilot Instructions (Python + Qt + DoIP + Ethernet)

## 1) Mục tiêu dự án
- Ứng dụng desktop bằng **Qt (PySide6 ưu tiên, hoặc PyQt6)** để giao tiếp chẩn đoán ECU qua **DoIP (ISO 13400)** trên **Ethernet**.
- Tách bạch rõ: UI (Qt) ↔ service/logic (DoIP, UDS) ↔ transport (TCP/UDP sockets).

## 2) Tech stack & conventions
- Python >= 3.10
- Qt binding: ưu tiên **PySide6** (nếu project dùng PyQt6 thì giữ nguyên, không tự ý đổi).
- Networking:
  - TCP cho DoIP diagnostic messages
  - UDP cho DoIP vehicle identification/announcement (khi cần)
- Coding style:
  - Type hints đầy đủ, ưu tiên `dataclasses`
  - Logging qua `logging` module (không print)
  - Format: black, import sort: isort
  - Tuân thủ SOLID, ưu tiên composition hơn inheritance

## 3) Kiến trúc thư mục mong muốn
- `app/`
  - `ui/` (Qt widgets, dialogs, viewmodels)
  - `core/` (state machine, domain logic)
  - `transport/` (socket, tcp/udp, reconnection)
  - `doip/` (packet encode/decode, routing activation, keepalive)
  - `uds/` (nếu có: UDS services, DID, DTC…)
  - `utils/` (logger, config, helpers)
- Không để code networking nặng trực tiếp trong lớp QWidget/QMainWindow.

## 4) Quy tắc Qt/UI (cực quan trọng)
- **Không block UI thread**: mọi I/O (socket, scan, connect, receive) chạy ở worker thread hoặc asyncio loop riêng.
- Nếu dùng Qt thread:
  - dùng `QThread` + `QObject` worker + `Signal/Slot`
  - UI chỉ nhận signal và cập nhật view
- Nếu dùng asyncio:
  - không trộn lung tung với Qt event loop; nếu có, dùng chiến lược rõ ràng (vd: qasync) và ghi chú.
- Cập nhật UI:
  - Chỉ cập nhật UI từ main thread (qua signals hoặc `QMetaObject.invokeMethod`).
  - File ui_mainwindow.py được gen ra từ file ui_mainwindow.ui thông qua script ui_to_py.bat, không chỉnh sửa trực tiếp.
  - Muốn chỉnh sửa UI, chỉ được phép modify file ui_mainwindow.ui và chạy lại script ui_to_py.bat để gen lại file ui_mainwindow.py.
  
## 5) Quy tắc DoIP (ISO 13400) & Ethernet
- Implement/giữ các thành phần chính:
  - DoIP header parse/serialize (protocol version, inverse version, payload type, payload length)
  - Routing Activation (client → gateway)
  - Alive check / keep-alive (nếu hệ thống yêu cầu)
  - Vehicle identification (khi cần: UDP discovery/announce)
- Không hardcode magic numbers: tạo `Enum`/`IntEnum` cho payload types, return codes.
- Encode/decode:
  - Rõ endianness (network byte order: big-endian)
  - Validate length trước khi parse
  - Tách hàm: `pack_*`, `unpack_*`
- Socket:
  - Timeouts rõ ràng
  - Reconnect strategy có backoff
  - Clean shutdown (close socket, stop worker) khi user thoát app

## 6) Error handling & reliability
- Mọi thao tác network phải có:
  - timeout, retry policy (khi phù hợp)
  - error mapping → message dễ hiểu cho UI (vd: “Gateway từ chối routing activation: code …”)
- Không swallow exception: log + raise hoặc chuyển thành domain error.
- Khi mất kết nối: phát signal trạng thái, UI phản ánh “Disconnected/Reconnecting”.

## 7) Bảo mật & an toàn
- Không log raw payload nhạy cảm ở level INFO; đưa vào DEBUG và có truncate (vd: max 256 bytes).
- Không commit secrets/keys. Config qua `.env` hoặc file cấu hình mẫu.

## 8) Testing & tooling
- Viết unit test cho:
  - DoIP packet encode/decode
  - state machine (connect → routing activation → diag tx/rx)
- Mock sockets khi test.
- Mọi PR nên kèm test cho phần parser/serializer.

## 9) Hướng dẫn khi Copilot sinh code
Khi tạo code mới, Copilot phải:
- Ưu tiên tạo lớp/ module nhỏ, rõ trách nhiệm.
- Đảm bảo **UI không bị block**.
- Có type hints + docstring ngắn gọn.
- Viết logging hợp lý (debug cho packet dumps, info cho state changes).
- Không tự ý thay đổi framework (PySide6 ↔ PyQt6) nếu repo đã chọn 1 cái.
- Nếu cần lựa chọn thiết kế, ưu tiên: maintainable, testable, thread-safe.

## 10) Mẫu interface khuyến nghị (để Copilot bám theo)
- `DoIPClient`:
  - `connect(ip, port)`
  - `routing_activate(source_addr, target_addr, activation_type)`
  - `send_diag(source_addr, target_addr, uds_payload: bytes)`
  - `close()`
- `Transport`:
  - `open()`, `close()`, `send()`, `recv_loop(callback)`
- `UiController/ViewModel`:
  - signal: `statusChanged`, `logMessage`, `rxMessage`, `errorOccurred`

> Nếu repo đã có conventions riêng, ưu tiên tuân theo conventions hiện có.

## 11) Ngôn ngữ sử dụng
- Viết comment, docstring, log message bằng tiếng Anh.
- Không tự ý tạo thêm file readme hướng dẫn riêng biệt.
- Nếu có thắc mắc về yêu cầu, hãy hỏi người review code.
- Ưu tiên sự rõ ràng, dễ bảo trì hơn là code quá tối ưu phức tạp.

## 12) Tóm tắt
- Tách UI ↔ logic ↔ transport rõ ràng.
- Không block UI thread.
- Tuân thủ DoIP chuẩn.
- Viết code có type hints, logging, error handling đầy đủ.
- Giữ kiến trúc module rõ ràng, dễ test.
- Ưu tiên maintainability, readability, reliability.

## 13) Các file test code và document tes
- Các file sẽ được tạo trong thư mục test, các document liên quan đến việc test cũng sẽ được tạo trong đó luôn
- Mọi test code đều phải tuân theo các quy tắc đã nêu ở trên, đặc biệt là không block UI thread và có logging đầy đủ.
---description: This file provides instructions for using GitHub Copilot to generate code for a Python desktop application
that communicates with ECUs via DoIP over Ethernet using Qt for the UI.