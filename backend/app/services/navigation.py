"""Checkpoint-level museum navigation graph based on verified TOPIC001 floor directory (Section 3.7)."""
from collections import deque

NAVIGATION_DISCLAIMER = (
    "Chỉ dẫn lộ trình theo điểm mốc (checkpoint) và khu trưng bày dựa trên sơ đồ tầng Bảo tàng Đà Nẵng "
    "(42–44 Bạch Đằng / 31 Trần Phú). Đây là chỉ dẫn theo khu vực, không phải định vị GPS trong nhà."
)

CHECKPOINTS: list[dict] = [
    {
        "id": "CP01",
        "name": "Sảnh đón tiếp & Quầy bán vé",
        "floor": "Tầng 1 (L1)",
        "floor_order": 1,
        "zone": "Cổng vào 31 Trần Phú",
        "description": "Khu vực quầy Thông tin & Bán vé, Khu trưng bày có thời hạn và lối vào thang máy/thang cuốn phía Đông.",
        "group_ids": [],
        "topic_ids": [],
        "qr_payload": "museum://checkpoint/CP01",
    },
    {
        "id": "CP02",
        "name": "Cụm thang cuốn & thang máy phía Đông (Tầng 1)",
        "floor": "Tầng 1 (L1)",
        "floor_order": 1,
        "zone": "Trục giao thông đứng",
        "description": "Điểm trung chuyển lên Khu trưng bày chính ở Tầng 2, Tầng 3 hoặc xuống Hầm gửi xe B1.",
        "group_ids": [],
        "topic_ids": [],
        "qr_payload": "museum://checkpoint/CP02",
    },
    {
        "id": "CP03",
        "name": "Cửa vào Khu trưng bày chính — Tổng quan & Tự nhiên",
        "floor": "Tầng 2 (L2)",
        "floor_order": 2,
        "zone": "Nhóm 1 (GROUP01)",
        "description": "Bảng giới thiệu tổng quan, bức tường ảnh lịch sử, phim định hướng, Thiên nhiên, Hệ sinh thái biển và Địa chất khoáng sản.",
        "group_ids": ["GROUP01"],
        "topic_ids": ["TOPIC001", "TOPIC002", "TOPIC003", "TOPIC004"],
        "qr_payload": "museum://checkpoint/CP03",
    },
    {
        "id": "CP04",
        "name": "Không gian Khảo cổ, Làng xã & Đô thị Đà Nẵng",
        "floor": "Tầng 2 (L2)",
        "floor_order": 2,
        "zone": "Nhóm 2 (GROUP02)",
        "description": "Hành lang vòng quanh giếng trời: Văn hóa Sa Huỳnh, Champa, Làng xã, Thương cảng thời Nguyễn và Đô thị Đà Nẵng đến 1975.",
        "group_ids": ["GROUP02"],
        "topic_ids": [f"TOPIC{i:03d}" for i in range(5, 13)],
        "qr_payload": "museum://checkpoint/CP04",
    },
    {
        "id": "CP05",
        "name": "Khu trưng bày kho mở & Thang lên Tầng 3",
        "floor": "Tầng 2 (L2)",
        "floor_order": 2,
        "zone": "Kết nối Tầng 2 ↔ Tầng 3",
        "description": "Liền kề Khu trưng bày kho mở (High Density Exhibition) và lối thang nối lên Khu trưng bày chính Tầng 3.",
        "group_ids": [],
        "topic_ids": [],
        "qr_payload": "museum://checkpoint/CP05",
    },
    {
        "id": "CP06",
        "name": "Không gian Lịch sử đấu tranh & Cách mạng (1858–1975)",
        "floor": "Tầng 3 (L3)",
        "floor_order": 3,
        "zone": "Nhóm 3 (GROUP03)",
        "description": "Tuyến trưng bày từ Thành Điện Hải (1858–1860), phong trào yêu nước, kháng chiến chống Pháp – Mỹ đến Chiến dịch giải phóng Đà Nẵng 29/3/1975.",
        "group_ids": ["GROUP03"],
        "topic_ids": [f"TOPIC{i:03d}" for i in range(13, 28)],
        "qr_payload": "museum://checkpoint/CP06",
    },
    {
        "id": "CP07",
        "name": "Không gian Chứng tích chiến tranh & Phát triển sau 1975",
        "floor": "Tầng 3 (L3)",
        "floor_order": 3,
        "zone": "Nhóm 4 (GROUP04)",
        "description": "Chứng tích chiến tranh, khắc phục hậu quả da cam, thời kỳ Bao cấp, Đổi mới và tầm nhìn Đà Nẵng tương lai.",
        "group_ids": ["GROUP04"],
        "topic_ids": [f"TOPIC{i:03d}" for i in range(28, 33)],
        "qr_payload": "museum://checkpoint/CP07",
    },
    {
        "id": "CP08",
        "name": "Không gian Văn hóa, Sinh kế & Nghệ thuật xứ Quảng",
        "floor": "Tầng 3 (L3)",
        "floor_order": 3,
        "zone": "Nhóm 5 (GROUP05)",
        "description": "Văn hóa người Việt xứ Quảng, Văn hóa biển, Nghề nông, Nghề thủ công truyền thống, Nghệ thuật trình diễn (Tuồng – Bài chòi) và Đèn cổ.",
        "group_ids": ["GROUP05"],
        "topic_ids": [f"TOPIC{i:03d}" for i in range(33, 39)],
        "qr_payload": "museum://checkpoint/CP08",
    },
]

# Directed edge instructions with approximate walking seconds
EDGES: list[tuple[str, str, int, str]] = [
    ("CP01", "CP02", 25, "Từ Sảnh đón tiếp (31 Trần Phú), đi thẳng về phía Đông tới cụm thang cuốn và thang máy."),
    ("CP02", "CP01", 25, "Từ cụm thang phía Đông Tầng 1, đi thẳng ra Sảnh đón tiếp và Quầy Thông tin – Bán vé."),
    ("CP02", "CP03", 45, "Đi thang cuốn hoặc thang máy từ Tầng 1 lên Tầng 2, rẽ theo biển chỉ dẫn vào Cửa Khu trưng bày chính."),
    ("CP03", "CP02", 45, "Ra khỏi cửa Khu trưng bày chính Tầng 2, đi thang cuốn hoặc thang máy xuống Tầng 1."),
    ("CP03", "CP04", 35, "Đi dọc hành lang theo mũi tên tuyến tham quan quanh giếng trời trung tâm sang Khu Khảo cổ, Làng xã & Đô thị."),
    ("CP04", "CP03", 35, "Quay ngược dọc hành lang quanh giếng trời Tầng 2 về Khu Tổng quan & Tự nhiên."),
    ("CP04", "CP05", 30, "Tiếp tục hết vòng hành lang Tầng 2 ngang qua Khu trưng bày kho mở để tới cụm thang nối Tầng 3."),
    ("CP05", "CP04", 30, "Từ cụm thang Tầng 2, đi vào hành lang Khu Khảo cổ, Làng xã & Đô thị."),
    ("CP03", "CP05", 35, "Đi theo hành lang phía Đông cạnh giếng trời Tầng 2 để tới cụm thang nối lên Tầng 3."),
    ("CP05", "CP03", 35, "Từ cụm thang Tầng 2, men hành lang phía Đông về cửa vào Khu Tổng quan & Tự nhiên."),
    ("CP05", "CP06", 45, "Lên thang cuốn hoặc thang máy từ Tầng 2 lên Tầng 3, bước vào tuyến Lịch sử đấu tranh & Cách mạng (1858–1975)."),
    ("CP06", "CP05", 45, "Từ Khu Lịch sử đấu tranh Tầng 3, đi thang cuốn hoặc thang máy xuống Tầng 2."),
    ("CP06", "CP07", 35, "Đi tiếp theo mạch tuyến tham quan Tầng 3 qua khu Chiến dịch 1975 sang Không gian Chứng tích chiến tranh & Phát triển sau 1975."),
    ("CP07", "CP06", 35, "Quay lại dọc hành lang Tầng 3 về Khu Lịch sử đấu tranh & Cách mạng."),
    ("CP07", "CP08", 35, "Tiếp tục theo lối vòng giếng trời Tầng 3 qua mục Đà Nẵng tương lai sang Không gian Văn hóa, Sinh kế & Nghệ thuật xứ Quảng."),
    ("CP08", "CP07", 35, "Quay ngược hành lang Tầng 3 về Khu Chứng tích chiến tranh & Phát triển sau 1975."),
    ("CP08", "CP05", 45, "Rời Khu Văn hóa & Nghệ thuật Tầng 3 theo lối ra cạnh cụm thang phía Đông để xuống Tầng 2."),
    ("CP05", "CP08", 45, "Lên thang lên Tầng 3, đi trực tiếp theo lối phải sang Khu Văn hóa, Sinh kế & Nghệ thuật xứ Quảng."),
]

CHECKPOINT_BY_ID: dict[str, dict] = {cp["id"]: cp for cp in CHECKPOINTS}
TOPIC_TO_CHECKPOINT: dict[str, str] = {
    tid: cp["id"] for cp in CHECKPOINTS for tid in cp["topic_ids"]
}

_ADJ: dict[str, list[tuple[str, int, str]]] = {cp["id"]: [] for cp in CHECKPOINTS}
for src, dst, secs, instruction in EDGES:
    _ADJ[src].append((dst, secs, instruction))


def find_checkpoint(checkpoint_id: str) -> dict | None:
    return CHECKPOINT_BY_ID.get(checkpoint_id.strip().upper())


def find_checkpoint_for_topic(topic_id: str) -> dict | None:
    cp_id = TOPIC_TO_CHECKPOINT.get(topic_id.strip().upper())
    return CHECKPOINT_BY_ID.get(cp_id) if cp_id else None


def compute_route(from_id: str, to_id: str) -> dict:
    start = find_checkpoint(from_id)
    end = find_checkpoint(to_id)
    if start is None:
        raise KeyError(f"Không tìm thấy điểm xuất phát: {from_id}")
    if end is None:
        raise KeyError(f"Không tìm thấy điểm đích: {to_id}")

    if start["id"] == end["id"]:
        return {
            "mode": "checkpoint_graph",
            "disclaimer": NAVIGATION_DISCLAIMER,
            "from_checkpoint": start,
            "to_checkpoint": end,
            "already_there": True,
            "estimated_seconds": 0,
            "path": [start],
            "steps": [
                {
                    "step": 1,
                    "from_id": start["id"],
                    "to_id": end["id"],
                    "floor": end["floor"],
                    "instruction": f"Bạn đang ở ngay khu vực {end['name']} ({end['floor']}).",
                    "estimated_seconds": 0,
                }
            ],
        }

    # BFS shortest hop path across the museum checkpoint graph
    queue = deque([[start["id"]]])
    visited = {start["id"]}
    edge_lookup = {(s, d): (secs, instr) for s, d, secs, instr in EDGES}
    found_path: list[str] | None = None

    while queue:
        path = queue.popleft()
        cur = path[-1]
        if cur == end["id"]:
            found_path = path
            break
        for nxt, _, _ in _ADJ.get(cur, []):
            if nxt not in visited:
                visited.add(nxt)
                queue.append(path + [nxt])

    if not found_path:
        raise ValueError("Chưa có tuyến kết nối giữa hai điểm mốc này.")

    steps = []
    total_seconds = 0
    for idx in range(len(found_path) - 1):
        a, b = found_path[idx], found_path[idx + 1]
        secs, instr = edge_lookup[(a, b)]
        total_seconds += secs
        steps.append(
            {
                "step": idx + 1,
                "from_id": a,
                "to_id": b,
                "floor": CHECKPOINT_BY_ID[b]["floor"],
                "instruction": instr,
                "estimated_seconds": secs,
            }
        )

    return {
        "mode": "checkpoint_graph",
        "disclaimer": NAVIGATION_DISCLAIMER,
        "from_checkpoint": start,
        "to_checkpoint": end,
        "already_there": False,
        "estimated_seconds": total_seconds,
        "path": [CHECKPOINT_BY_ID[cid] for cid in found_path],
        "steps": steps,
    }
