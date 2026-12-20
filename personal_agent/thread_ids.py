"""One main checkpoint thread per owned conversation; runs remain audit IDs."""
import json


def main_thread_id(user_id,session_id,run_id=None):
    return f'{user_id}:{session_id}'


def legacy_main_thread_id(user_id,session_id,run_id):
    return f'{user_id}:{session_id}:{run_id}'


def recorded_thread_id(db,user_id,session_id,run_id):
    saved=db.one("SELECT payload FROM events WHERE run_id=? AND kind='main_checkpoint_thread' ORDER BY id LIMIT 1",(run_id,))
    return json.loads(saved['payload'])['thread_id'] if saved else main_thread_id(user_id,session_id)


def checkpoint_thread_id(db,user_id,session_id,run_id,*,resume=False):
    owned=db.one('SELECT id FROM runs WHERE id=? AND user_id=? AND session_id=?',(run_id,user_id,session_id))
    if not owned:raise LookupError('Run not found')
    saved=db.one("SELECT payload FROM events WHERE run_id=? AND kind='main_checkpoint_thread' ORDER BY id LIMIT 1",(run_id,))
    if saved:return json.loads(saved['payload'])['thread_id']
    thread=legacy_main_thread_id(user_id,session_id,run_id) if resume else main_thread_id(user_id,session_id)
    db.event(run_id,'main_checkpoint_thread',{'thread_id':thread,'conversation_thread':not resume,
        'legacy_resume':resume})
    return thread
