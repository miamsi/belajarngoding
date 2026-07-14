# version 2 — adds a curriculum-driven "Learning Path" (zero to data analyst)
import streamlit as st
import os
import sys
import io
import json
import traceback
from datetime import datetime, timezone
from groq import Groq
from streamlit_ace import st_ace
from supabase import create_client, Client

st.set_page_config(page_title="Python Fluency Trainer", page_icon="🐍", layout="wide")

# --- INITIALIZATION ---
if "GROQ_API_KEY" in st.secrets:
    groq_client = Groq(api_key=st.secrets["GROQ_API_KEY"])
else:
    groq_client = Groq(api_key=os.environ.get("GROQ_API_KEY"))

# Initialize Supabase client
@st.cache_resource
def init_supabase() -> Client:
    url = st.secrets.get("SUPABASE_URL") or os.environ.get("SUPABASE_URL")
    key = st.secrets.get("SUPABASE_KEY") or os.environ.get("SUPABASE_KEY")
    return create_client(url, key)

supabase = init_supabase()

DIAGNOSTIC_ID = "diag_000"
MASTERY_SCORE_THRESHOLD = 80
MASTERY_INSTANT_SCORE = 92
MASTERY_PASSES_REQUIRED = 2

# Initialize session state variables
_defaults = {
    "session_id": None,
    "category": "Custom Chat",
    "difficulty": "Adaptive",
    "challenge": "",
    "current_code": "",
    "feedback": "",
    "hint": "",
    "run_output": None,
    "run_error": None,
    "error_explanation": "",
    "active_topic_id": None,   # curriculum topic id this challenge is tied to, if any
    "last_score": None,        # last structured score from evaluate_code / diagnostic
    "diagnostic_taken": False,
    "editor_version": 0,       # bumped whenever code is injected externally (new challenge, loaded session)
}
for key, value in _defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value

# --- DATABASE FUNCTIONS: SESSIONS (unchanged behavior) ---
def save_session_to_db(code, status="in_progress", feedback=""):
    data = {
        "category": st.session_state.category,
        "difficulty": st.session_state.difficulty,
        "challenge": st.session_state.challenge,
        "current_code": code,
        "status": status,
        "ai_feedback": feedback
    }

    if st.session_state.session_id:
        supabase.table("python_fluency_sessions").update(data).eq("id", st.session_state.session_id).execute()
    else:
        response = supabase.table("python_fluency_sessions").insert(data).execute()
        st.session_state.session_id = response.data[0]['id']

def load_session_from_db(session_id):
    response = supabase.table("python_fluency_sessions").select("*").eq("id", session_id).execute()
    if response.data:
        data = response.data[0]
        st.session_state.session_id = data['id']
        st.session_state.category = data['category']
        st.session_state.difficulty = data['difficulty']
        st.session_state.challenge = data['challenge']
        st.session_state.current_code = data['current_code']
        st.session_state.feedback = data['ai_feedback'] or ""
        st.session_state.hint = ""
        st.session_state.run_output = None
        st.session_state.run_error = None
        st.session_state.error_explanation = ""
        st.session_state.active_topic_id = None
        st.session_state.last_score = None
        st.session_state.editor_version += 1

def delete_session_from_db(session_id):
    supabase.table("python_fluency_sessions").delete().eq("id", session_id).execute()

def get_in_progress_sessions():
    response = supabase.table("python_fluency_sessions").select("id, category, difficulty, created_at").eq("status", "in_progress").order("created_at", desc=True).execute()
    return response.data

def get_skill_profile():
    response = supabase.table("python_fluency_sessions").select("category, difficulty").eq("status", "completed").execute()
    return response.data

# --- DATABASE FUNCTIONS: CURRICULUM / MASTERY ---
def get_curriculum():
    response = supabase.table("curriculum_topics").select("*").order("sort_order").execute()
    return response.data

def get_progress_map():
    response = supabase.table("topic_progress").select("*").execute()
    return {row["topic_id"]: row for row in response.data}

def ensure_curriculum_initialized(curriculum, progress_map):
    """Create a topic_progress row for any curriculum topic that doesn't have one yet."""
    missing = [t for t in curriculum if t["id"] not in progress_map]
    for topic in missing:
        initial_status = "available" if not topic["prereqs"] else "locked"
        supabase.table("topic_progress").insert({
            "topic_id": topic["id"],
            "status": initial_status,
            "attempts": 0,
            "passes": 0,
            "best_score": None,
        }).execute()
    return len(missing) > 0

def refresh_unlocks(curriculum, progress_map):
    """Flip any 'locked' topic to 'available' once all its prereqs are mastered."""
    mastered = {tid for tid, row in progress_map.items() if row["status"] == "mastered"}
    changed = False
    for topic in curriculum:
        row = progress_map.get(topic["id"])
        if row and row["status"] == "locked" and all(p in mastered for p in topic["prereqs"]):
            supabase.table("topic_progress").update({"status": "available"}).eq("topic_id", topic["id"]).execute()
            changed = True
    return changed

def sync_curriculum_state():
    """Call before reading curriculum state: initializes rows and unlocks topics. Returns (curriculum, progress_map)."""
    curriculum = [t for t in get_curriculum() if t["id"] != DIAGNOSTIC_ID]
    progress_map = get_progress_map()
    if ensure_curriculum_initialized(curriculum, progress_map):
        progress_map = get_progress_map()
    if refresh_unlocks(curriculum, progress_map):
        progress_map = get_progress_map()
    return curriculum, progress_map

def get_next_topic(curriculum, progress_map):
    for topic in curriculum:
        row = progress_map.get(topic["id"])
        if row and row["status"] in ("available", "in_progress"):
            return topic, row
    return None, None

def upsert_progress(topic_id, score=None, force_status=None):
    """Record an attempt (with optional score) against a topic and return its resulting status."""
    now = datetime.now(timezone.utc).isoformat()
    existing = supabase.table("topic_progress").select("*").eq("topic_id", topic_id).execute().data

    if existing:
        row = existing[0]
        attempts = row["attempts"] + (1 if score is not None else 0)
        passes = row["passes"] + (1 if score is not None and score >= MASTERY_SCORE_THRESHOLD else 0)
        best_score = max(row["best_score"] or 0, score or 0) if score is not None else row["best_score"]
        new_status = force_status or row["status"]
        if score is not None:
            if passes >= MASTERY_PASSES_REQUIRED or (best_score or 0) >= MASTERY_INSTANT_SCORE:
                new_status = "mastered"
            elif new_status == "available":
                new_status = "in_progress"
        supabase.table("topic_progress").update({
            "status": new_status,
            "best_score": best_score,
            "attempts": attempts,
            "passes": passes,
            "last_attempt_at": now,
        }).eq("topic_id", topic_id).execute()
        return new_status
    else:
        attempts = 1 if score is not None else 0
        passes = 1 if score is not None and score >= MASTERY_SCORE_THRESHOLD else 0
        new_status = force_status or ("in_progress" if score is not None else "available")
        if score is not None and (passes >= MASTERY_PASSES_REQUIRED or score >= MASTERY_INSTANT_SCORE):
            new_status = "mastered"
        supabase.table("topic_progress").insert({
            "topic_id": topic_id,
            "status": new_status,
            "best_score": score,
            "attempts": attempts,
            "passes": passes,
            "last_attempt_at": now,
        }).execute()
        return new_status

def difficulty_for_attempts(attempts):
    if attempts == 0:
        return "Beginner"
    elif attempts <= 2:
        return "Intermediate"
    return "Advanced"

def _parse_json_response(raw_text):
    """Best-effort parse of an LLM response that should be pure JSON, tolerating code fences."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    cleaned = cleaned.strip()
    return json.loads(cleaned)

# --- EXECUTION & AI FUNCTIONS ---
def execute_user_code(code_string):
    old_stdout = sys.stdout
    redirected_output = sys.stdout = io.StringIO()
    try:
        exec(code_string, {})
        output = redirected_output.getvalue()
        return output, None
    except Exception:
        error_msg = traceback.format_exc()
        return redirected_output.getvalue(), error_msg
    finally:
        sys.stdout = old_stdout

def explain_error(user_code, error_traceback):
    prompt = f"""
    You are a helpful Python mentor. The user encountered the following runtime error:
    {error_traceback}
    Here is their code:
    ```python
    {user_code}
    ```
    Please explain exactly what went wrong in plain English, and show the correct way to write it. Keep it concise and educational.
    """
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4,
        max_tokens=500
    )
    st.session_state.error_explanation = response.choices[0].message.content

def reset_workspace_states():
    st.session_state.session_id = None
    st.session_state.current_code = ""
    st.session_state.feedback = ""
    st.session_state.hint = ""
    st.session_state.run_output = None
    st.session_state.run_error = None
    st.session_state.error_explanation = ""
    st.session_state.last_score = None
    st.session_state.editor_version += 1

def generate_challenge(category, difficulty, target_module):
    prompt = f"""
    You are an expert Python coding instructor. Generate a practical, real-world Python coding challenge.
    Category: {category}
    Difficulty: {difficulty}
    Target Module/Concept: {target_module if target_module else 'Any appropriate module for the category'}

    The challenge should specifically require the user to utilize the Target Module/Concept if one is provided.
    The challenge should test python fluency. Do NOT provide the solution. Only provide:
    1. The Scenario
    2. The Goal
    3. The Expected Input/Output format
    """
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        max_tokens=500
    )
    st.session_state.challenge = response.choices[0].message.content
    st.session_state.category = category
    st.session_state.difficulty = difficulty
    st.session_state.active_topic_id = None
    reset_workspace_states()

def generate_challenge_from_chat(user_concern):
    prompt = f"""
    You are an expert Python coding instructor and an intelligent agent.
    The user has expressed the following concern or area they want to practice:
    "{user_concern}"

    First, identify the appropriate Python concept, module, and difficulty based on this concern.
    Then, generate a practical, real-world Python coding challenge to help them practice.
    Do NOT provide the solution. Only provide:
    1. The Scenario (including the module/concept you selected for them)
    2. The Goal
    3. The Expected Input/Output format
    """
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        max_tokens=500
    )
    st.session_state.challenge = response.choices[0].message.content
    st.session_state.category = "Adaptive Chat"
    st.session_state.difficulty = "Adaptive"
    st.session_state.active_topic_id = None
    reset_workspace_states()

def generate_challenge_for_topic(topic, progress_row):
    """Curriculum-driven challenge generation, difficulty auto-scaled by attempt count."""
    difficulty = difficulty_for_attempts(progress_row["attempts"])
    prompt = f"""
    You are an expert Python coding instructor building one step of a structured curriculum
    for someone learning Python in order to become a data analyst.

    Topic: {topic['title']}
    Focus areas for this topic: {topic['focus']}
    Difficulty: {difficulty}
    Attempts so far on this topic: {progress_row['attempts']}, best score so far: {progress_row['best_score'] or 0}

    Generate a practical, real-world Python coding challenge that specifically exercises this
    topic's focus areas. Frame it as a realistic data-analyst task where possible (messy exports,
    stakeholder questions, dashboards, reports). Do NOT provide the solution. Only provide:
    1. The Scenario
    2. The Goal
    3. The Expected Input/Output format
    """
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        max_tokens=500
    )
    st.session_state.challenge = response.choices[0].message.content
    st.session_state.category = topic["title"]
    st.session_state.difficulty = difficulty
    reset_workspace_states()
    st.session_state.active_topic_id = topic["id"]

def generate_diagnostic(curriculum):
    early_topics = [t for t in curriculum if t["phase"] in (1, 2, 3)]
    topic_list = "\n".join(f"- {t['id']}: {t['title']} ({t['focus']})" for t in early_topics)
    prompt = f"""
    You are building a single diagnostic Python challenge to quickly assess a learner's existing
    skill across these topics:
    {topic_list}

    Write ONE combined, realistic scenario that naturally requires touching several of these
    topics at once, so a single code submission reveals which topics the learner already knows.
    Do not provide a solution. Present it as Scenario / Goal / Expected Input-Output, same as a
    normal challenge.
    """
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.6,
        max_tokens=500
    )
    st.session_state.challenge = response.choices[0].message.content
    st.session_state.category = "Diagnostic"
    st.session_state.difficulty = "Adaptive"
    reset_workspace_states()
    st.session_state.active_topic_id = DIAGNOSTIC_ID
    st.session_state.diagnostic_taken = True

def evaluate_diagnostic(user_code, curriculum):
    early_topic_ids = [t["id"] for t in curriculum if t["phase"] in (1, 2, 3)]
    prompt = f"""
    You are grading a diagnostic Python submission against this challenge:
    {st.session_state.challenge}

    Submitted code:
    ```python
    {user_code}
    ```

    From this list of topic ids: {early_topic_ids}

    Respond ONLY with valid JSON, no markdown fences, no preamble, in exactly this shape:
    {{"mastered_topic_ids": ["..."], "summary": "<2-3 sentence plain-English summary of what they already know and what to focus on next>"}}

    Only include a topic id if the code demonstrates clear, correct, fluent command of it.
    Be conservative — an empty or partial list is fine if the evidence is thin.
    """
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
        max_tokens=500
    )
    raw = response.choices[0].message.content
    try:
        parsed = _parse_json_response(raw)
    except Exception:
        parsed = {"mastered_topic_ids": [], "summary": raw}

    for topic_id in parsed.get("mastered_topic_ids", []):
        upsert_progress(topic_id, score=MASTERY_INSTANT_SCORE)

    return parsed

def generate_hint(user_code):
    prompt = f"""
    You are a supportive Python programming mentor.
    The user is currently stuck on this challenge:
    {st.session_state.challenge}

    Here is their current code attempt:
    ```python
    {user_code}
    ```
    Analyze their progress. Give them a subtle, intelligent hint or nudge toward the solution.
    Do NOT provide the complete working code solution. Focus on guidance. Keep it concise.
    """
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.6,
        max_tokens=300
    )
    st.session_state.hint = response.choices[0].message.content

def evaluate_code(user_code):
    """Grades the submission and returns a structured score, driving curriculum mastery."""
    prompt = f"""
    You are a senior Python Data Analyst reviewing a junior's code.
    Here is the original challenge:
    {st.session_state.challenge}

    Here is the user's submitted Python code:
    ```python
    {user_code}
    ```
    Evaluate this code based on:
    1. Correctness: Does it actually solve the problem?
    2. Fluency: Is it Pythonic? (Are they utilizing the right libraries effectively, avoiding unnecessary loops, using built-ins?)
    3. Readability & Elegance: Is the code clean and well-structured?

    Respond ONLY with valid JSON, no markdown fences, no preamble, in exactly this shape:
    {{"score": <0-100 overall>, "correctness": <0-100>, "fluency": <0-100>, "feedback": "<markdown-formatted constructive feedback, ending with an optimized, highly fluent version of the code>"}}
    """
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4,
        max_tokens=900
    )
    raw = response.choices[0].message.content
    try:
        parsed = _parse_json_response(raw)
        st.session_state.feedback = parsed.get("feedback", raw)
        st.session_state.last_score = parsed.get("score")
    except Exception:
        # Fall back gracefully if the model didn't return clean JSON
        st.session_state.feedback = raw
        st.session_state.last_score = None
    return st.session_state.last_score

# --- UI LAYOUT ---
st.title("🐍 Python Fluency Trainer")
st.markdown("Bridge the gap between syntax knowledge and real-world execution.")

# --- SIDEBAR: CONFIGURATION & HISTORY ---
with st.sidebar:
    st.header("⚙️ Challenge Setup")

    setup_mode = st.radio("Setup Method", ["Learning Path", "Chat Agent", "Manual Hardcoding"])

    if setup_mode == "Manual Hardcoding":
        category_input = st.selectbox("Select Domain", [
            "Data Manipulation (Pandas)",
            "Financial Analytics & Modeling",
            "Data Visualization",
            "Automation & OS Scripting",
            "API Data Fetching"
        ])
        target_module = st.text_input("Target Module / Library (Optional)", placeholder="e.g., pandas.groupby, yfinance")
        difficulty_input = st.select_slider("Difficulty", options=["Beginner", "Intermediate", "Advanced"])

        if st.button("Generate Challenge", type="primary", use_container_width=True):
            with st.spinner("Drafting your challenge..."):
                generate_challenge(category_input, difficulty_input, target_module)
                save_session_to_db("")
                st.toast("Challenge successfully generated!", icon="🎯")

    elif setup_mode == "Chat Agent":
        user_concern = st.text_area("Tell the Agent what you want to practice:", placeholder="e.g., I keep messing up mapping data between tables...")
        if st.button("Analyze & Generate", type="primary", use_container_width=True):
            if not user_concern:
                st.warning("Please type your concern first.")
            else:
                with st.spinner("Analyzing concern and drafting your challenge..."):
                    generate_challenge_from_chat(user_concern)
                    save_session_to_db("")
                    st.toast("Custom challenge generated!", icon="🤖")

    else:  # Learning Path
        curriculum, progress_map = sync_curriculum_state()
        if not curriculum:
            st.warning("No curriculum found. Run `seed_curriculum.sql` in Supabase first.")
        else:
            mastered_count = sum(1 for r in progress_map.values() if r["status"] == "mastered")
            st.progress(mastered_count / len(curriculum))
            st.caption(f"{mastered_count} / {len(curriculum)} topics mastered")

            if not st.session_state.diagnostic_taken:
                if st.button("🧭 Take diagnostic (optional)", use_container_width=True):
                    with st.spinner("Building your diagnostic..."):
                        generate_diagnostic(curriculum)
                        save_session_to_db("")
                        st.toast("Diagnostic ready — check the workspace", icon="🧭")

            next_topic, next_row = get_next_topic(curriculum, progress_map)
            if next_topic:
                st.caption(f"Next up: **{next_topic['title']}**")
                if st.button("▶️ Generate next challenge", type="primary", use_container_width=True):
                    with st.spinner("Building your challenge..."):
                        generate_challenge_for_topic(next_topic, next_row)
                        save_session_to_db("")
                        st.toast(f"Challenge for {next_topic['title']} ready!", icon="🎯")
            else:
                st.success("🎉 All curriculum topics mastered!")

    st.divider()

    st.header("📂 Load Saved Session")
    in_progress = get_in_progress_sessions()
    if in_progress:
        session_options = {f"{s['category']} ({s['difficulty']}) - {s['created_at'][:10]}": s['id'] for s in in_progress}
        selected_session_label = st.selectbox("Select a session to resume", options=list(session_options.keys()))
        load_col, delete_col = st.columns(2)
        with load_col:
            if st.button("Load", use_container_width=True):
                load_session_from_db(session_options[selected_session_label])
                st.rerun()
        with delete_col:
            if st.button("🗑️ Delete", use_container_width=True):
                deleted_id = session_options[selected_session_label]
                delete_session_from_db(deleted_id)
                if st.session_state.session_id == deleted_id:
                    reset_workspace_states()
                    st.session_state.challenge = ""
                st.toast("Session deleted.", icon="🗑️")
                st.rerun()
    else:
        st.caption("No active sessions found.")

# --- MAIN WORKSPACE ---
if not st.session_state.challenge:
    st.info("👈 **Welcome!** Generate a challenge from the sidebar (try **Learning Path** for a guided zero-to-data-analyst track) or load a saved session to open your workspace.")
else:
    main_tab1, main_tab2, main_tab3 = st.tabs(["💻 Active Workspace", "🗺️ My Path", "📊 Skill Profile"])

    with main_tab1:
        with st.expander("📖 **Current Challenge Details**", expanded=True):
            st.info(st.session_state.challenge)
            if st.session_state.active_topic_id and st.session_state.active_topic_id != DIAGNOSTIC_ID:
                st.caption(f"🗺️ Curriculum topic: `{st.session_state.active_topic_id}`")
            elif st.session_state.active_topic_id == DIAGNOSTIC_ID:
                st.caption("🧭 This is your diagnostic — one submission is graded across multiple topics at once.")

        st.markdown("##### Code Editor")
        user_code = st_ace(
            value=st.session_state.current_code,
            placeholder="# Write your solution here...\n# Hint: Think about readability and vectorization.",
            language="python",
            theme="monokai",
            keybinding="vscode",
            font_size=14,
            tab_size=4,
            height=350,
            auto_update=False,
            key=f"python_fluency_editor_{st.session_state.editor_version}"
        )

        st.session_state.current_code = user_code

        btn_col1, btn_col2, btn_col3, btn_col4 = st.columns([1, 1, 1, 1.2])

        with btn_col1:
            if st.button("▶️ Run Code", use_container_width=True):
                if not user_code or user_code.strip() == "":
                    st.toast("Please write some code before running.", icon="⚠️")
                else:
                    st.session_state.error_explanation = ""
                    st.session_state.run_output, st.session_state.run_error = execute_user_code(user_code)
                    if st.session_state.run_error:
                        with st.spinner("Analyzing error..."):
                            explain_error(user_code, st.session_state.run_error)
                    st.toast("Code executed.", icon="✅")

        with btn_col2:
            if st.button("Get a Hint 🤔", use_container_width=True):
                if not user_code or user_code.strip() == "":
                    st.toast("Write some code first so I know where you are stuck!", icon="⚠️")
                else:
                    with st.spinner("Analyzing your workspace for a hint..."):
                        generate_hint(user_code)

        with btn_col3:
            if st.button("💾 Save & Pause", use_container_width=True):
                save_session_to_db(user_code, status="in_progress")
                st.toast("Session saved successfully! You can resume later from the sidebar.", icon="💾")

        with btn_col4:
            if st.button("Submit for Review 🚀", type="primary", use_container_width=True):
                if not user_code or user_code.strip() == "":
                    st.toast("Please write some code before submitting.", icon="⚠️")
                else:
                    with st.spinner("Reviewing your code..."):
                        if st.session_state.active_topic_id == DIAGNOSTIC_ID:
                            curriculum = [t for t in get_curriculum() if t["id"] != DIAGNOSTIC_ID]
                            result = evaluate_diagnostic(user_code, curriculum)
                            st.session_state.feedback = result.get("summary", "")
                            save_session_to_db(user_code, status="completed", feedback=st.session_state.feedback)
                            unlocked = len(result.get("mastered_topic_ids", []))
                            st.session_state.active_topic_id = None
                            st.toast(f"Diagnostic complete — {unlocked} topic(s) marked mastered!", icon="🧭")
                        else:
                            score = evaluate_code(user_code)
                            save_session_to_db(user_code, status="completed", feedback=st.session_state.feedback)
                            if st.session_state.active_topic_id:
                                new_status = upsert_progress(
                                    st.session_state.active_topic_id,
                                    score=score if score is not None else 0
                                )
                                if new_status == "mastered":
                                    st.toast("🏆 Topic mastered! New topics may be unlocked in My Path.", icon="🏆")
                                else:
                                    st.toast("Review complete! Task marked as completed.", icon="✅")
                            else:
                                st.toast("Review complete! Task marked as completed.", icon="✅")

        st.markdown("---")

        out_tab1, out_tab2, out_tab3 = st.tabs(["🖥️ Terminal Output", "💡 Hint", "🤖 Senior Dev Review"])

        with out_tab1:
            if st.session_state.run_output is None and st.session_state.run_error is None:
                st.caption("Hit 'Run Code' to see your terminal output here.")
            else:
                if st.session_state.run_output:
                    st.code(st.session_state.run_output, language="text")
                if st.session_state.run_error:
                    st.error("Runtime Error Encountered:")
                    st.code(st.session_state.run_error, language="python")
                    if st.session_state.error_explanation:
                        st.markdown("#### 🛠️ What went wrong:")
                        st.info(st.session_state.error_explanation)

        with out_tab2:
            if st.session_state.hint:
                st.warning(st.session_state.hint)
            else:
                st.caption("Hit 'Get a Hint' if you need a conceptual nudge.")

        with out_tab3:
            if st.session_state.feedback:
                if st.session_state.last_score is not None:
                    st.metric("Score", f"{st.session_state.last_score} / 100")
                st.success(st.session_state.feedback)
            else:
                st.caption("Hit 'Submit for Review' to get feedback on your code fluency.")

    with main_tab2:
        st.header("🗺️ Your Learning Path")
        st.markdown("A guided track from zero to data analyst. Topics unlock as their prerequisites are mastered.")

        curriculum, progress_map = sync_curriculum_state()
        if not curriculum:
            st.warning("No curriculum found. Run `seed_curriculum.sql` in Supabase to populate `curriculum_topics`.")
        else:
            mastered_count = sum(1 for r in progress_map.values() if r["status"] == "mastered")
            st.progress(mastered_count / len(curriculum))
            st.caption(f"{mastered_count} / {len(curriculum)} topics mastered")

            status_icon = {"mastered": "✅", "in_progress": "🟡", "available": "🔵", "locked": "⚪"}
            phases = {}
            for t in curriculum:
                phases.setdefault(t["phase"], []).append(t)

            for phase_num in sorted(phases):
                st.markdown(f"#### Phase {phase_num}")
                for t in phases[phase_num]:
                    row = progress_map.get(t["id"], {})
                    status = row.get("status", "locked")
                    icon = status_icon.get(status, "⚪")
                    cols = st.columns([0.06, 0.6, 0.34])
                    cols[0].markdown(icon)
                    cols[1].markdown(f"**{t['title']}**")
                    cols[1].caption(t["focus"])
                    score_txt = f"best score: {row['best_score']}" if row.get("best_score") is not None else "not attempted"
                    cols[2].caption(f"{status} · {score_txt}")
                st.divider()

    with main_tab3:
        st.header("📊 Your Python Skill Profile")
        st.markdown("This section tracks all the challenges you have successfully completed and reviewed.")

        profile_data = get_skill_profile()
        if profile_data:
            categories = {}
            for row in profile_data:
                cat = row['category']
                diff = row['difficulty']
                if cat not in categories:
                    categories[cat] = {"Beginner": 0, "Intermediate": 0, "Advanced": 0, "Adaptive": 0}
                if diff in categories[cat]:
                    categories[cat][diff] += 1
                else:
                    categories[cat]["Adaptive"] += 1

            for cat, diffs in categories.items():
                st.markdown(f"#### {cat}")
                col1, col2, col3, col4 = st.columns(4)
                col1.metric("Beginner", diffs.get("Beginner", 0))
                col2.metric("Intermediate", diffs.get("Intermediate", 0))
                col3.metric("Advanced", diffs.get("Advanced", 0))
                col4.metric("Adaptive", diffs.get("Adaptive", 0))
                st.divider()
        else:
            st.info("No completed tasks yet. Submit a challenge for review to start building your profile!")
