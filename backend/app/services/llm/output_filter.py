"""LLM の出力から「思考過程」を取り除くフィルタ。

qwen3 などの推論モデルは、答えの前に <think>…</think> で考えた内容を出すことがある。
しかもストリーミングでは文字が少しずつ届くので、タグが途中で切れて届くこともある。
そこで「状態」を持ったフィルタで、届いた文字を順番に処理する。

  状態 detect   : 出力の先頭を見て、思考から始まるか判定中
  状態 thinking : 思考の中（表示しない）
  状態 answer   : 本文（そのまま表示する）
"""

OPEN = "<think>"
CLOSE = "</think>"

# think=false を指定しても思考を出力してしまうことがあるモデル
_THINKING_MODEL_PREFIXES = ("qwen3", "deepseek-r1", "study-partner")


def is_thinking_model(model: str) -> bool:
    return model.lower().startswith(_THINKING_MODEL_PREFIXES)


class ThinkFilter:
    def __init__(self, assume_thinking: bool = False):
        # 推論モデルは、開始タグなしで思考を始め </think> だけ出すことがある
        self.state = "thinking" if assume_thinking else "detect"
        self.buffer = ""

    def feed(self, chunk: str) -> str:
        """新しく届いた文字列を受け取り、表示してよい部分だけを返す。"""
        self.buffer += chunk
        out = ""
        while True:
            if self.state == "detect":
                stripped = self.buffer.lstrip()
                if stripped.startswith(OPEN):
                    self.state = "thinking"
                    self.buffer = stripped[len(OPEN) :]
                    continue
                if len(stripped) < len(OPEN) and OPEN.startswith(stripped):
                    return out  # まだ判定できない。続きを待つ
                self.state = "answer"
                continue
            if self.state == "thinking":
                idx = self.buffer.find(CLOSE)
                if idx < 0:
                    return out
                self.buffer = self.buffer[idx + len(CLOSE) :].lstrip()
                self.state = "answer"
                continue
            # answer
            out += self.buffer
            self.buffer = ""
            return out

    def flush(self) -> str:
        """生成が終わったときに呼ぶ。閉じタグが来ないまま終わったら、それは思考ではなく本文だったとみなす。"""
        rest = self.buffer
        self.buffer = ""
        if self.state == "thinking":
            return rest.replace(OPEN, "").strip()
        return rest


def strip_thinking(text: str) -> str:
    """ストリーミングでない出力用。"""
    f = ThinkFilter()
    return (f.feed(text) + f.flush()).strip()
