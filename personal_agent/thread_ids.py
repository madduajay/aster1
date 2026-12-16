"""Checkpoint identity is distinct from the conversation session identity."""


def main_thread_id(user_id,session_id,run_id):
    return f'{user_id}:{session_id}:{run_id}'
