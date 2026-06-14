"""Word 题库解析器 —— 支持选择题和判断题"""
import re
from docx import Document


def parse_docx(filepath: str) -> list[dict]:
    """解析 Word 题库文档，返回题目列表

    每道题返回:
    {
        'type': 'choice' | 'true_false',
        'question_text': str,
        'option_a': str, 'option_b': str, 'option_c': str, 'option_d': str,
        'correct_answer': 'A'|'B'|'C'|'D'|'正确'|'错误',
        'explanation': str,
    }
    """
    doc = Document(filepath)
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]

    questions = []
    i = 0
    while i < len(paragraphs):
        text = paragraphs[i]

        # 判断是否是题目段落（以"数字. "开头）
        q_match = re.match(r'^(\d+)\.\s+(.+)', text, re.DOTALL)

        if q_match:
            q_content = q_match.group(2)

            # 判断是否是选择题：内容中包含 A.B.C.D. 选项标记
            has_options = bool(re.search(r'[A-D]\.\s', q_content))

            if has_options:
                # ── 选择题 ──
                question_text, options = _parse_choice(q_content)
                q_type = 'choice'
            else:
                # ── 判断题 ──
                question_text = q_content
                options = {}
                q_type = 'true_false'

            # 下一段应为答案
            i += 1
            if i < len(paragraphs):
                correct_answer, explanation = _parse_answer(paragraphs[i])
            else:
                correct_answer, explanation = '', ''

            questions.append({
                'type': q_type,
                'question_text': question_text.strip(),
                'option_a': options.get('A', ''),
                'option_b': options.get('B', ''),
                'option_c': options.get('C', ''),
                'option_d': options.get('D', ''),
                'correct_answer': correct_answer,
                'explanation': explanation.strip(),
            })

        i += 1

    return questions


def _parse_choice(content: str) -> tuple[str, dict]:
    """从含选项的段落中分离题目文本和选项"""
    lines = content.split('\n')
    lines = [l.strip() for l in lines if l.strip()]

    question_lines = []
    options = {}

    for line in lines:
        # 匹配 "A. xxx" "B、xxx" "C)xxx" 等格式
        opt_match = re.match(r'^([A-D])\s*[.、．)\s]\s*(.*)', line, re.IGNORECASE)
        if opt_match:
            options[opt_match.group(1).upper()] = opt_match.group(2).strip()
        else:
            question_lines.append(line)

    # 如果没拆分出题目文本，fallback：取第一个非选项行
    question_text = '\n'.join(question_lines) if question_lines else content

    return question_text, options


def _parse_answer(text: str) -> tuple[str, str]:
    """解析答案段落，返回 (答案, 解析)

    支持格式:
    - "答案 C - 解析内容"
    - "答案 正确 - 解析内容"
    - "答案正确 - 解析内容"（无空格）
    - "答案 错误 — 解析内容"（全角破折号）
    - "案案 错误 - 解析内容"（OCR 错字）
    """
    # 纠正常见 OCR 错误
    text = text.replace('案案', '答案')

    # 匹配: 答案 + 可选空格 + 答案内容 + 可选空格 + 分隔符 + 解析
    match = re.match(r'答案\s*(\S+?)\s*[-–—－]\s*(.*)', text)
    if match:
        answer = match.group(1).strip()
        explanation = match.group(2).strip()

        answer = _normalize_answer(answer)
        return answer, explanation

    # 无分隔符: "答案正确" / "答案 A"
    match = re.match(r'答案\s*(.+)', text)
    if match:
        answer = _normalize_answer(match.group(1).strip())
        return answer, ''

    # 完全无法识别
    return '', text


def _normalize_answer(raw: str) -> str:
    """统一答案格式"""
    raw = raw.strip().rstrip('.。')
    if raw in ('正确', '对', '√', 'True', 'true', '是', 'YES', 'yes'):
        return '正确'
    if raw in ('错误', '错', '×', 'False', 'false', '否', 'NO', 'no'):
        return '错误'
    upper = raw.upper()
    if upper in ('A', 'B', 'C', 'D'):
        return upper
    return raw
