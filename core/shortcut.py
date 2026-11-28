class Shortcut:
    def __init__(self):
        self.down = False
        self.owns_recording = False

    def update(self, down, push_to_talk, active):
        pressed = down and not self.down
        released = self.down and not down
        self.down = down
        if pressed:
            if not active:
                self.owns_recording = push_to_talk
                return "start"
            if not push_to_talk:
                return "stop"
        if released:
            owned = self.owns_recording
            self.owns_recording = False
            if owned and active:
                return "stop"
        return None


class ModifierHold:
    def __init__(self):
        self.started = None
        self.triggered = False
        self.blocked = False

    def update(self, held, other_key, now):
        if not held:
            action = "stop" if self.triggered else None
            self.started = None
            self.triggered = False
            self.blocked = False
            return action
        if other_key:
            self.blocked = True
            if self.triggered:
                self.triggered = False
                return "cancel"
        if self.blocked or self.triggered:
            return None
        if self.started is None:
            self.started = now
        elif now - self.started >= 0.25:
            self.triggered = True
            return "start"
        return None
