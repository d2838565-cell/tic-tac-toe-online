from flask import Flask, render_template
from flask_socketio import SocketIO, join_room, emit
import secrets
import string

app = Flask(__name__)
app.config["SECRET_KEY"] = secrets.token_hex(16)
socketio = SocketIO(app, cors_allowed_origins=[])

# Игровые комнаты хранятся в памяти сервера.
rooms = {}
WIN_LINES = [
    [0, 1, 2], [3, 4, 5], [6, 7, 8],
    [0, 3, 6], [1, 4, 7], [2, 5, 8],
    [0, 4, 8], [2, 4, 6]
]


def public_state(room):
    return {
        "board": room["board"],
        "turn": room["turn"],
        "status": room["status"],
        "winner": room["winner"],
        "players": len(room["players"])
    }


def find_winner(board):
    for line in WIN_LINES:
        a, b, c = line
        if board[a] and board[a] == board[b] == board[c]:
            return board[a], line
    return None, []


@app.route("/")
def index():
    return render_template("index.html")


@socketio.on("create_room")
def create_room():
    alphabet = string.ascii_uppercase + string.digits
    code = "".join(secrets.choice(alphabet) for _ in range(5))
    while code in rooms:
        code = "".join(secrets.choice(alphabet) for _ in range(5))

    rooms[code] = {
        "players": { },
        "board": [""] * 9,
        "turn": "X",
        "status": "waiting",
        "winner": None
    }
    rooms[code]["players"][__import__("flask").request.sid] = "X"
    join_room(code)
    emit("room_joined", {"code": code, "mark": "X", "state": public_state(rooms[code])})


@socketio.on("join_room")
def join_existing_room(data):
    code = str(data.get("code", "")).strip().upper()[:5]
    room = rooms.get(code)

    if not room:
        emit("error_message", {"message": "Комната не найдена. Проверь код."})
        return
    if len(room["players"]) >= 2:
        emit("error_message", {"message": "В этой комнате уже два игрока."})
        return

    sid = __import__("flask").request.sid
    if sid in room["players"]:
        emit("error_message", {"message": "Ты уже находишься в этой комнате."})
        return

    room["players"][sid] = "O"
    room["status"] = "playing"
    join_room(code)
    emit("room_joined", {"code": code, "mark": "O", "state": public_state(room)})
    socketio.emit("state_update", public_state(room), to=code)


@socketio.on("make_move")
def make_move(data):
    code = str(data.get("code", "")).strip().upper()
    index = data.get("index")
    room = rooms.get(code)
    sid = __import__("flask").request.sid

    if not room or sid not in room["players"]:
        emit("error_message", {"message": "Сначала подключись к комнате."})
        return
    if room["status"] != "playing":
        return
    if not isinstance(index, int) or not 0 <= index < 9:
        return

    mark = room["players"][sid]
    if mark != room["turn"] or room["board"][index] != "":
        return

    room["board"][index] = mark
    winner, line = find_winner(room["board"])

    if winner:
        room["status"] = "finished"
        room["winner"] = winner
    elif all(room["board"]):
        room["status"] = "draw"
    else:
        room["turn"] = "O" if mark == "X" else "X"

    state = public_state(room)
    state["winning_line"] = line
    socketio.emit("state_update", state, to=code)


@socketio.on("restart_game")
def restart_game(data):
    code = str(data.get("code", "")).strip().upper()
    room = rooms.get(code)
    sid = __import__("flask").request.sid

    if not room or sid not in room["players"] or len(room["players"]) != 2:
        return

    room["board"] = [""] * 9
    room["turn"] = "X"
    room["status"] = "playing"
    room["winner"] = None
    socketio.emit("state_update", public_state(room), to=code)


@socketio.on("disconnect")
def on_disconnect():
    sid = __import__("flask").request.sid
    for code, room in list(rooms.items()):
        if sid in room["players"]:
            del room["players"][sid]
            socketio.emit("opponent_left", {}, to=code)
            # Комната закрывается, чтобы второй игрок мог создать новую.
            del rooms[code]
            break


if __name__ == "__main__":
    print("Сервер запущен: http://127.0.0.1:8000")
    socketio.run(
        app,
        host="0.0.0.0",
        port=8000,
        debug=False,
        allow_unsafe_werkzeug=True
    )