import cv2
import mediapipe as mp
import socket
import json
import time

# 1. 기존 nCube(Thyme) 소켓 설정 유지
HOST = '127.0.0.1'
PORT = 3105
CONTAINER_NAME = "facial_recognition"  # conf.js의 컨테이너(ctname) 이름과 맞춰주세요

try:
    upload_client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    upload_client.connect((HOST, PORT))
    SOCKET_CONNECTED = True
    print(f"[INFO] Mobius(nCube) 소켓 연결 성공: {HOST}:{PORT}")
except Exception as e:
    SOCKET_CONNECTED = False
    print(f"[WARN] 소켓 연결 실패(단독 테스트 모드로 실행): {e}")

def send_cin(con, msg):
    cin = {'ctname': con, 'con': msg}
    payload = json.dumps(cin) + '<EOF>'
    if SOCKET_CONNECTED:
        try:
            upload_client.sendall(payload.encode('utf-8'))
            print(f"[SEND] {payload} -> {con}")
        except Exception as e:
            print(f"[ERROR] 전송 실패: {e}")
    else:
        print(f"[TEST MODE] 상태 변경 감지: {msg}")

# 2. MediaPipe Pose 초기화
mp_pose = mp.solutions.pose
mp_drawing = mp.solutions.drawing_utils
pose = mp_pose.Pose(
    min_detection_confidence=0.5,
    min_tracking_confidence=0.5
)

# 3. 상태 변수 초기화
current_state = "NORMAL"
last_sent_state = None
last_seen_time = time.time()
returned_time = None

ABSENT_THRESHOLD = 2.0    # 2초간 안 보이면 ABSENT
RETURNED_DURATION = 3.0   # RETURNED 표시 후 3초 뒤 NORMAL로 자동 복귀

# 웹캠 시작
cap = cv2.VideoCapture(0)

# 시작 시 초기 상태 전송
send_cin(CONTAINER_NAME, current_state)
last_sent_state = current_state

while True:
    ret, frame = cap.read()
    if not ret:
        break

    frame = cv2.flip(frame, 1)
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    results = pose.process(rgb_frame)
    now = time.time()

    person_detected = False
    hand_raised = False

    if results.pose_landmarks:
        person_detected = True
        last_seen_time = now
        landmarks = results.pose_landmarks.landmark

        # 코(0), 왼쪽 손목(15), 오른쪽 손목(16) 좌표 (y값이 작을수록 화면 위쪽)
        nose_y = landmarks[mp_pose.PoseLandmark.NOSE].y
        left_wrist_y = landmarks[mp_pose.PoseLandmark.LEFT_WRIST].y
        right_wrist_y = landmarks[mp_pose.PoseLandmark.RIGHT_WRIST].y

        # 왼손 또는 오른손이 코보다 높이 올라가면 질문(손들기)으로 판정
        if left_wrist_y < nose_y or right_wrist_y < nose_y:
            hand_raised = True

        # 화면에 관절 표시
        mp_drawing.draw_landmarks(
            frame, results.pose_landmarks, mp_pose.POSE_CONNECTIONS
        )

    # 4. 상태 전이 로직 (4-State Finite Machine)
    if not person_detected:
        if now - last_seen_time >= ABSENT_THRESHOLD:
            current_state = "ABSENT"
            returned_time = None
    else:
        if current_state == "ABSENT":
            # 이석 상태에서 다시 나타나면 RETURNED로 전환
            current_state = "RETURNED"
            returned_time = now
        elif current_state == "RETURNED":
            # RETURNED 유지 시간(3초)이 지나면 NORMAL로 복귀
            if returned_time and (now - returned_time >= RETURNED_DURATION):
                current_state = "NORMAL"
                returned_time = None
        else:
            # 평소 상태: 손들면 QUESTION, 아니면 NORMAL
            current_state = "QUESTION" if hand_raised else "NORMAL"

    # 5. 상태가 바뀔 때만 Mobius(nCube)로 전송
    if current_state != last_sent_state:
        send_cin(CONTAINER_NAME, current_state)
        last_sent_state = current_state

    # 화면에 현재 상태 텍스트 표시
    color_map = {
        "NORMAL": (255, 255, 255),
        "QUESTION": (0, 0, 255),
        "ABSENT": (0, 255, 0),
        "RETURNED": (0, 255, 255)
    }
    cv2.putText(
        frame, f"STATE: {current_state}", (20, 50),
        cv2.FONT_HERSHEY_SIMPLEX, 1.2,
        color_map.get(current_state, (255, 255, 255)), 3, cv2.LINE_AA
    )

    cv2.imshow("Classroom Monitor", frame)

    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
if SOCKET_CONNECTED:
    upload_client.close()
