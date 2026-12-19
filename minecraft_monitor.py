# -*- coding: utf-8 -*-
import json
import requests
import paho.mqtt.client as mqtt
from mcpi.minecraft import Minecraft

# ========= 1. Mobius / MQTT 설정 (conf.js 값 반영) =========
MOBIUS_HOST = "127.0.0.1"   # ※ Mobius 서버가 실행 중인 PC의 IP 주소로 확인하세요!
HTTP_PORT = 7579
CSE_BASE = "Mobius"
CSE_ID = "Mobius2"            # 토픽용이므로 앞의 '/'는 제거

MQTT_HOST = MOBIUS_HOST
MQTT_PORT = 1883

AE_NAME = "SOPHIE_DEMO"       # conf.js의 ae.name과 일치
AE_ID = f"S{AE_NAME}"         # SSOPHIE_DEMO
CLIENT_ID = "classroom_monitor"

CNT_NAME = "facial_recognition"  # conf.js의 컨테이너 이름과 일치
SUB_RN = "sub_classroom"

# ========= 2. Minecraft 연결 및 강의실 좌표 설정 =========
mc = Minecraft.create()

# 현재 내 위치 기준으로 공중에 평지와 강의실 벽·문·신호등 생성
# ※ 나중에 블록을 직접 예쁘게 꾸미신 후에는 아래 CREATE_ROOM = False 로 바꿔주세요!
CREATE_ROOM = True

pos = mc.player.getTilePos()
base_x, base_y, base_z = pos.x, 80, pos.z
wall_x, wall_y, wall_z = base_x + 5, base_y, base_z

if CREATE_ROOM:
    # 주변 공간 청소 및 석영 바닥 깔기
    mc.setBlocks(base_x - 10, base_y, base_z - 10, base_x + 10, base_y + 10, base_z + 10, 0)
    mc.setBlocks(base_x - 10, base_y - 1, base_z - 10, base_x + 10, base_y - 1, base_z + 10, 155)
    # 기본 벽 세우기
    mc.setBlocks(wall_x, wall_y, wall_z - 3, wall_x, wall_y + 4, wall_z + 3, 155)
    # 캐릭터 이동
    mc.player.setTilePos(base_x, base_y, base_z)
    mc.postToChat("강의실 세팅 완료! Mobius 신호 대기 중...")

# ========= 3. 상태별 문 개폐 및 2x2 신호등 제어 함수 =========
def set_classroom_state(state):
    state = state.strip().upper()
    if state == "NORMAL":
        mc.setBlocks(wall_x, wall_y, wall_z - 1, wall_x, wall_y + 1, wall_z, 20)        # 문 닫힘(유리)
        mc.setBlocks(wall_x, wall_y + 2, wall_z - 1, wall_x, wall_y + 3, wall_z, 35, 0) # 흰색
        mc.postToChat("[NORMAL] 정상 착석 - 문 닫힘 / 흰색등")

    elif state == "QUESTION":
        mc.setBlocks(wall_x, wall_y, wall_z - 1, wall_x, wall_y + 1, wall_z, 20)
        mc.setBlocks(wall_x, wall_y + 2, wall_z - 1, wall_x, wall_y + 3, wall_z, 35, 14) # 빨간색
        mc.postToChat("[QUESTION] 질문 요청 감지! - 빨간등 ON")

    elif state == "ABSENT":
        mc.setBlocks(wall_x, wall_y, wall_z - 1, wall_x, wall_y + 1, wall_z, 0)         # 문 열림(공기)
        mc.setBlocks(wall_x, wall_y + 2, wall_z - 1, wall_x, wall_y + 3, wall_z, 35, 5)  # 초록색
        mc.postToChat("[ABSENT] 자리 이석 감지! - 문 열림 / 초록등 ON")

    elif state == "RETURNED":
        mc.setBlocks(wall_x, wall_y, wall_z - 1, wall_x, wall_y + 1, wall_z, 20)
        mc.setBlocks(wall_x, wall_y + 2, wall_z - 1, wall_x, wall_y + 3, wall_z, 35, 4)  # 노란색
        mc.postToChat("[RETURNED] 일시 외출 복귀 - 문 닫힘 / 노란등 ON")

    else:
        print(f"[WARN] 알 수 없는 상태 값 수신: {state}")

# ========= 4. Mobius 구독(Subscription) 생성 =========
def ensure_subscription():
    url = f"http://{MOBIUS_HOST}:{HTTP_PORT}/{CSE_BASE}/{AE_NAME}/{CNT_NAME}"
    headers = {
        "Accept": "application/json",
        "X-M2M-RI": "ri-sub",
        "X-M2M-Origin": AE_ID,
        "Content-Type": "application/vnd.onem2m-res+json; ty=23"
    }
    payload = {
        "m2m:sub": {
            "rn": SUB_RN,
            "enc": {"net": [3]},  # 새 데이터(cin) 생성 시 알림
            "nu": [f"mqtt://{MQTT_HOST}/{AE_ID}?ct=json"],
            "exc": 0
        }
    }
    try:
        res = requests.post(url, headers=headers, json=payload, timeout=5)
        if res.status_code == 201:
            print("[SUB] 구독 생성 완료")
        elif res.status_code == 409:
            print("[SUB] 이미 구독이 존재함 → 정상 진행")
        else:
            print(f"[SUB-ERROR] {res.status_code} {res.text}")
    except Exception as e:
        print(f"[SUB-ERROR] Mobius 서버 연결 실패: {e}")

# ========= 5. MQTT 콜백 및 실행 =========
def on_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode())
        cin = payload["pc"]["m2m:sgn"]["nev"]["rep"]["m2m:cin"]
        state = str(cin["con"]).strip()
        print(f"[NOTI] 상태 수신: {state}")
        set_classroom_state(state)
    except Exception as e:
        print(f"[MQTT-PARSE-ERROR] {e}")

if __name__ == "__main__":
    set_classroom_state("NORMAL")  # 시작 시 초기 상태
    ensure_subscription()

    client = mqtt.Client(client_id=CLIENT_ID, clean_session=True)
    client.on_message = on_message
    client.connect(MQTT_HOST, MQTT_PORT, 60)

    topic = f"/oneM2M/req/{CSE_ID}/{AE_ID}/json"
    client.subscribe(topic, qos=0)
    print(f"[MQTT] 구독 시작: {topic}")
    client.loop_forever()