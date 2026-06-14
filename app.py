"""Flask 应用 —— API 路由和页面渲染"""
import os
from flask import Flask, request, jsonify, render_template
from werkzeug.utils import secure_filename
from models import init_db, create_set, get_all_sets, delete_set
from models import insert_question, get_random_question, get_question_by_id
from models import get_wrong_questions, record_answer, get_stats
from models import create_session, get_session, update_session_progress, complete_session
from models import get_pending_session, get_wrong_question_ids, get_all_question_ids
from parser import parse_docx
import json
import random

UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
ALLOWED_EXTENSIONS = {'docx'}

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER


def allowed_file(filename: str) -> bool:
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# ─── 页面 ────────────────────────────────────────────────

@app.route('/')
def index():
    return render_template('index.html')


# ─── 题库 API ────────────────────────────────────────────

@app.route('/api/sets', methods=['GET'])
def api_get_sets():
    """获取所有题库"""
    sets = get_all_sets()
    return jsonify(sets)


@app.route('/api/sets/<int:set_id>', methods=['DELETE'])
def api_delete_set(set_id):
    """删除题库"""
    delete_set(set_id)
    return jsonify({'ok': True})


@app.route('/api/upload', methods=['POST'])
def api_upload():
    """上传 Word 文档并解析入库"""
    file = request.files.get('file')
    if not file or file.filename == '':
        return jsonify({'error': '未选择文件'}), 400
    if not allowed_file(file.filename):
        return jsonify({'error': '只支持 .docx 文件'}), 400

    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    original_name = file.filename
    filename = secure_filename(file.filename)
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(filepath)

    try:
        questions = parse_docx(filepath)
    except Exception as e:
        return jsonify({'error': f'解析失败: {str(e)}'}), 400

    if not questions:
        return jsonify({'error': '文档中未识别到题目，请检查格式'}), 400

    # 创建题库并批量插入题目（用原始文件名作为题库名）
    set_name = os.path.splitext(original_name)[0]
    set_id = create_set(set_name)

    choice_count = 0
    tf_count = 0
    for q in questions:
        insert_question(
            set_id=set_id,
            q_type=q['type'],
            question_text=q['question_text'],
            option_a=q['option_a'],
            option_b=q['option_b'],
            option_c=q['option_c'],
            option_d=q['option_d'],
            correct_answer=q['correct_answer'],
            explanation=q['explanation'],
        )
        if q['type'] == 'choice':
            choice_count += 1
        else:
            tf_count += 1

    return jsonify({
        'ok': True,
        'set_id': set_id,
        'set_name': set_name,
        'total': len(questions),
        'choice_count': choice_count,
        'true_false_count': tf_count,
    })


# ─── 答题 API ────────────────────────────────────────────

@app.route('/api/questions/next', methods=['GET'])
def api_next_question():
    """随机获取下一道题目"""
    set_id = request.args.get('set_id', type=int)
    q = get_random_question(set_id)
    if not q:
        return jsonify({'error': '题库为空，请先上传题目'}), 404
    # 不返回正确答案给前端
    return jsonify({
        'id': q['id'],
        'type': q['type'],
        'question_text': q['question_text'],
        'option_a': q['option_a'],
        'option_b': q['option_b'],
        'option_c': q['option_c'],
        'option_d': q['option_d'],
        'set_name': q['set_name'],
    })


@app.route('/api/answer', methods=['POST'])
def api_answer():
    """提交答案，返回是否正确 + 正确答案 + 解析"""
    data = request.get_json()
    question_id = data.get('question_id')
    user_answer = data.get('answer', '').strip()

    if not question_id:
        return jsonify({'error': '缺少 question_id'}), 400

    q = get_question_by_id(question_id)
    if not q:
        return jsonify({'error': '题目不存在'}), 404

    is_correct = (user_answer == q['correct_answer'])
    record_answer(question_id, user_answer, is_correct)

    return jsonify({
        'is_correct': is_correct,
        'correct_answer': q['correct_answer'],
        'explanation': q['explanation'],
    })


# ─── 统计 API ────────────────────────────────────────────

@app.route('/api/stats', methods=['GET'])
def api_stats():
    """获取答题统计"""
    set_id = request.args.get('set_id', type=int)
    return jsonify(get_stats(set_id))


@app.route('/api/wrong-questions', methods=['GET'])
def api_wrong_questions():
    """获取错题列表"""
    set_id = request.args.get('set_id', type=int)
    questions = get_wrong_questions(set_id)
    return jsonify(questions)


# ─── Session API ────────────────────────────────────────

def _question_to_frontend(q: dict) -> dict:
    """将题目数据转为前端格式（隐藏答案）"""
    return {
        'id': q['id'],
        'type': q['type'],
        'question_text': q['question_text'],
        'option_a': q['option_a'],
        'option_b': q['option_b'],
        'option_c': q['option_c'],
        'option_d': q['option_d'],
        'set_name': q.get('set_name', ''),
    }


@app.route('/api/session/start', methods=['POST'])
def api_session_start():
    """创建/复用刷题会话，返回第一题 + session 信息"""
    data = request.get_json()
    set_id = data.get('set_id')
    mode = data.get('mode')  # 'quiz' | 'wrong' | 'full'
    force_restart = data.get('force_restart', False)

    if not set_id:
        return jsonify({'error': '请选择题库'}), 400
    if mode not in ('quiz', 'wrong', 'full'):
        return jsonify({'error': '无效模式'}), 400

    # --- 全面测试：检查是否有未完成的 session ---
    if mode == 'full' and not force_restart:
        pending = get_pending_session(set_id, 'full')
        if pending:
            q_ids = json.loads(pending['question_ids'])
            idx = pending['current_index']
            if idx < len(q_ids):
                q = get_question_by_id(q_ids[idx])
                if q:
                    return jsonify({
                        'session_id': pending['id'],
                        'question': _question_to_frontend(q),
                        'progress': {
                            'current': pending['completed_count'] + 1,
                            'total': len(q_ids),
                            'correct_count': pending['correct_count'],
                        },
                        'resumed': True,
                    })

    # --- 生成题目列表 ---
    if mode == 'quiz':
        all_ids = get_all_question_ids(set_id)
        count = min(30, len(all_ids))
        q_ids = random.sample(all_ids, count)
    elif mode == 'wrong':
        q_ids = get_wrong_question_ids(set_id)
        if not q_ids:
            return jsonify({'error': '没有错题，先去刷题吧～'}), 400
    elif mode == 'full':
        q_ids = get_all_question_ids(set_id)

    random.shuffle(q_ids)

    # --- 创建 session ---
    session_id = create_session(set_id, mode, q_ids)

    # --- 返回第一题 ---
    q = get_question_by_id(q_ids[0])
    if not q:
        return jsonify({'error': '题目不存在'}), 404

    return jsonify({
        'session_id': session_id,
        'question': _question_to_frontend(q),
        'progress': {
            'current': 1,
            'total': len(q_ids),
            'correct_count': 0,
        },
        'resumed': False,
    })


@app.route('/api/session/next', methods=['GET'])
def api_session_next():
    """获取 session 下一题"""
    session_id = request.args.get('session_id', type=int)
    if not session_id:
        return jsonify({'error': '缺少 session_id'}), 400

    s = get_session(session_id)
    if not s:
        return jsonify({'error': '会话不存在'}), 404

    q_ids = json.loads(s['question_ids'])
    next_idx = s['current_index'] + 1

    if next_idx >= len(q_ids):
        # 全部完成
        complete_session(session_id, 'completed')
        return jsonify({
            'finished': True,
            'summary': {
                'total': s['completed_count'],
                'correct': s['correct_count'],
                'accuracy': round(s['correct_count'] / s['completed_count'] * 100, 1) if s['completed_count'] > 0 else 0,
            }
        })

    update_session_progress(session_id, next_idx, s['completed_count'], s['correct_count'])

    q = get_question_by_id(q_ids[next_idx])
    if not q:
        return jsonify({'error': '题目不存在'}), 404

    return jsonify({
        'finished': False,
        'question': _question_to_frontend(q),
        'progress': {
            'current': next_idx + 1,  # 1-indexed 题号
            'total': len(q_ids),
            'correct_count': s['correct_count'],
        },
    })


@app.route('/api/session/answer', methods=['POST'])
def api_session_answer():
    """提交答案（在 session 上下文中）"""
    data = request.get_json()
    session_id = data.get('session_id')
    question_id = data.get('question_id')
    user_answer = data.get('answer', '').strip()

    if not session_id or not question_id:
        return jsonify({'error': '缺少参数'}), 400

    q = get_question_by_id(question_id)
    if not q:
        return jsonify({'error': '题目不存在'}), 404

    is_correct = (user_answer == q['correct_answer'])
    record_answer(question_id, user_answer, is_correct)

    # 更新 session 进度
    s = get_session(session_id)
    if s and s['status'] == 'in_progress':
        new_completed = s['completed_count'] + 1
        new_correct = s['correct_count'] + (1 if is_correct else 0)
        update_session_progress(session_id, s['current_index'],
                                new_completed, new_correct)

    return jsonify({
        'is_correct': is_correct,
        'correct_answer': q['correct_answer'],
        'explanation': q['explanation'],
    })


@app.route('/api/session/exit', methods=['POST'])
def api_session_exit():
    """提前退出会话"""
    data = request.get_json()
    session_id = data.get('session_id')
    if session_id:
        complete_session(session_id, 'exited')
    return jsonify({'ok': True})


@app.route('/api/session/resume', methods=['GET'])
def api_session_resume():
    """查询是否有未完成的 session"""
    set_id = request.args.get('set_id', type=int)
    mode = request.args.get('mode', 'full')
    if not set_id:
        return jsonify({'has_pending': False})

    pending = get_pending_session(set_id, mode)
    if pending:
        q_ids = json.loads(pending['question_ids'])
        return jsonify({
            'has_pending': True,
            'session_id': pending['id'],
            'completed_count': pending['completed_count'],
            'total': len(q_ids),
        })
    return jsonify({'has_pending': False})


@app.route('/api/session/summary', methods=['GET'])
def api_session_summary():
    """获取会话成绩总结"""
    session_id = request.args.get('session_id', type=int)
    if not session_id:
        return jsonify({'error': '缺少 session_id'}), 400

    s = get_session(session_id)
    if not s:
        return jsonify({'error': '会话不存在'}), 404

    return jsonify({
        'session_id': s['id'],
        'mode': s['mode'],
        'completed_count': s['completed_count'],
        'correct_count': s['correct_count'],
        'accuracy': round(s['correct_count'] / s['completed_count'] * 100, 1) if s['completed_count'] > 0 else 0,
        'total': len(json.loads(s['question_ids'])),
        'status': s['status'],
    })
