# version 1
import streamlit as st
import os
import sys
import io
import traceback
import json
import uuid
import hashlib
from groq import Groq
from streamlit_ace import st_ace
from supabase import create_client, Client

st.set_page_config(page_title="Python Fluency Trainer", page_icon="🐍", layout="wide")

# --- INITIALIZATION ---
if "GROQ_API_KEY" in st.secrets:
    groq_client = Groq(api_key=st.secrets["GROQ_API_KEY"])
else:
    groq_client = Groq(api_key=os.environ.get("GROQ_API_KEY"))

@st.cache_resource
def init_supabase() -> Client:
    url = st.secrets.get("SUPABASE_URL") or os.environ.get("SUPABASE_URL")
    key = st.secrets.get("SUPABASE_KEY") or os.environ.get("SUPABASE_KEY")
    return create_client(url, key)

supabase = init_supabase()

# --- SESSION STATE ---
if "current_user_id" not in st.session_state:
    st.session_state.current_user_id = None
if "current_username" not in st.session_state:
    st.session_state.current_username = ""
if "session_id" not in st.session_state:
    st.session_state.session_id = None
if "category" not in st.session_state:
    st.session_state.category = "Custom Chat"
if "difficulty" not in st.session_state:
    st.session_state.difficulty = "Adaptive"
if "challenge" not in st.session_state:
    st.session_state.challenge = ""
if "current_code" not in st.session_state:
    st.session_state.current_code = ""
if "feedback" not in st.session_state:
    st.session_state.feedback = ""
if "hint" not in st.session_state:
    st.session_state.hint = ""
if "run_output" not in st.session_state:
    st.session_state.run_output = None
if "run_error" not in st.session_state:
    st.session_state.run_error = None
if "error_explanation" not in st.session_state:
    st.session_state.error_explanation = ""
if "active_topic_id" not in st.session_state:
    st.session_state.active_topic_id = None

# --- AUTH & USER LOGIC ---
def get_user_uuid(username):
    # Deterministically generate a UUID based on the username
    return str(uuid.UUID(hashlib.md5(username.encode()).hexdigest()))

# --- DATABASE FUNCTIONS (Existing + Curriculum) ---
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

def get_in_progress_sessions():
    response = supabase.table("python_fluency_sessions").select("id, category, difficulty, created_at").eq("status", "in_progress").order("created_at", desc=True).execute()
    return response.data

def get_skill_profile():
    response = supabase.table("python_fluency_sessions").select("category, difficulty").eq("status", "completed").execute()
    return response.data

# -- CURRICULUM ENGINE --
def get_curriculum_data():
    topics = supabase.table("curriculum_topics").select("*").order("sort_order").execute().data
    progress = supabase.table("topic_progress").select("*").eq("user_id", st.session_state.current_user_id).execute().data
    progress_map = {p['topic_id']: p for p in progress}
    
    # Calculate unlock status locally based on prereqs
    for topic in topics:
        topic_id = topic['id']
        prereqs = topic['prereqs']
        
        is_locked = False
        for req in prereqs:
            req_prog = progress_map.get(req, {})
            if req_prog.get('status') != 'mastered':
                is_locked = True
                break
                
        current_status = progress_map.get(topic_id, {}).get('status', 'locked')
        
        if is_locked:
            topic['status'] = 'locked'
        elif current_status == 'locked': 
            topic['status'] = 'available'
        else:
            topic['status'] = current_status
            
        topic['best_score'] = progress_map.get(topic_id, {}).get('best_score', 0)
        topic['attempts'] = progress_map.get(topic_id, {}).get('attempts', 0)
        
    return topics

def update_topic_progress(topic_id, score):
    existing = supabase.table("topic_progress").select("*").eq("user_id", st.session_state.current_user_id).eq("topic_id", topic_id).execute().data
    
    attempts = 1
    best_score = score
    status = "in_progress"
    
    if existing:
        prev = existing[0]
        attempts = prev['attempts'] + 1
        best_score = max(score, prev.get('best_score') or 0)
        if score >= 92 or (score >= 80 and prev.get('best_score', 0) >= 80):
            status = "mastered"
            
        supabase.table("topic_progress").update({
            "best_score": best_score,
            "attempts": attempts,
            "status": status,
            "last_attempt_at": "now()"
        }).eq("user_id", st.session_state.current_user_id).eq("topic_id", topic_id).execute()
    else:
        if score >= 92: status = "mastered"
        supabase.table("topic_progress").insert({
            "user_id": st.session_state.current_user_id,
            "topic_id": topic_id,
            "status": status,
            "best_score": best_score,
            "attempts": attempts,
            "last_attempt_at": "now()"
        }).execute()

# --- EXECUTION & AI FUNCTIONS ---
def execute_user_code(code_string):
    old_stdout = sys.stdout
    redirected_output = sys.stdout = io.StringIO()
    try:
        exec(code_string, {})
        output = redirected_output.getvalue()
        return output, None
    except Exception as e:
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

def generate_challenge(category, difficulty, target_module, curriculum_focus=None):
    if curriculum_focus:
        context = f"This challenge is part of a Data Analyst curriculum. Focus specifically on: {curriculum_focus}."
    else:
        context = f"Target Module/Concept: {target_module if target_module else 'Any appropriate module for the category'}"
        
    prompt = f"""
    You are an expert Python coding instructor. Generate a highly detailed, practical, real-world Python coding challenge.
    Category/Phase: {category}
    Difficulty: {difficulty}
    {context}
    
    The challenge should specifically require the user to utilize the Target Module/Concept if one is provided.
    The challenge should test python fluency (e.g., using Pythonic idioms, list comprehensions, or Pandas vectorization if applicable).
    
    Provide a rich and clear description. Do NOT provide the solution. Only provide:
    1. The Scenario (Explain the context thoroughly)
    2. The Goal (What exactly needs to be built or fixed)
    3. The Expected Input/Output format (Provide concrete examples)
    """
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        max_tokens=600
    )
    st.session_state.challenge = response.choices[0].message.content
    st.session_state.category = category
    st.session_state.difficulty = difficulty
    reset_workspace_states()

def generate_challenge_from_chat(user_concern):
    prompt = f"""
    You are an expert Python coding instructor and an intelligent agent.
    The user has expressed the following concern or area they want to practice:
    "{user_concern}"
    
    First, identify the appropriate Python concept, module, and difficulty based on this concern.
    Then, generate a highly detailed, practical, real-world Python coding challenge to help them practice.
    
    Provide a rich and clear description. Do NOT provide the solution. Only provide:
    1. The Scenario (Explain the context thoroughly, including the module you selected)
    2. The Goal (What exactly needs to be built or fixed)
    3. The Expected Input/Output format (Provide concrete examples)
    """
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        max_tokens=600
    )
    st.session_state.challenge = response.choices[0].message.content
    st.session_state.category = "Adaptive Chat"
    st.session_state.difficulty = "Adaptive"
    reset_workspace_states()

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
    Do NOT provide the complete working code solution. Focus on guidance (e.g., suggesting a built-in method, pointing out a potential syntax trap, or correcting their algorithmic logic).
    Keep it concise.
    """
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.6,
        max_tokens=300
    )
    st.session_state.hint = response.choices[0].message.content

def evaluate_code(user_code):
    prompt = f"""
    You are a senior Data Analyst reviewing code. 
    Here is the original challenge:
    {st.session_state.challenge}
    
    Here is the user's submitted Python code:
    ```python
    {user_code}
    ```
    Evaluate based on Correctness, Fluency, and Readability.
    
    You MUST output valid JSON strictly in the following format:
    {{
        "score": <integer from 0 to 100>,
        "feedback": "<Your detailed constructive feedback and optimized version>"
    }}
    """
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4,
        response_format={"type": "json_object"}
    )
    
    try:
        result = json.loads(response.choices[0].message.content)
        st.session_state.feedback = result.get("feedback", "Review completed, but no feedback parsed.")
        return result.get("score", 0)
    except Exception as e:
        st.session_state.feedback = "Error parsing AI review. Feedback: " + response.choices[0].message.content
        return 0

# --- UI LAYOUT ---
st.title("🐍 Python Fluency Trainer")
st.markdown("Bridge the gap between syntax knowledge and real-world execution.")

# Profile Identity Login
if not st.session_state.current_user_id:
    st.sidebar.header("🔐 User Identity")
    username_input = st.sidebar.text_input("Enter a Username to save progress:")
    if st.sidebar.button("Login / Start"):
        if username_input:
            st.session_state.current_username = username_input
            st.session_state.current_user_id = get_user_uuid(username_input)
            st.rerun()
    st.stop()
else:
    st.sidebar.markdown(f"👤 **Logged in as:** {st.session_state.current_username}")
    if st.sidebar.button("Logout"):
        st.session_state.current_user_id = None
        st.session_state.current_username = ""
        st.rerun()

# --- SIDEBAR: CONFIGURATION & HISTORY ---
with st.sidebar:
    st.header("⚙️ Challenge Setup")
    
    setup_mode = st.radio("Setup Method", ["Data Analyst Curriculum", "Chat Agent", "Manual Hardcoding"])
    
    if setup_mode == "Data Analyst Curriculum":
        st.markdown("Follow the structured path from zero to hero.")
        curriculum_data = get_curriculum_data()
        
        phases = {}
        for t in curriculum_data:
            p = t['phase']
            if p not in phases: phases[p] = []
            phases[p].append(t)
            
        for phase_num, topics in phases.items():
            with st.expander(f"Phase {phase_num}", expanded=(phase_num == 1)):
                for t in topics:
                    status_icon = "🔒" if t['status'] == 'locked' else "🟢" if t['status'] == 'available' else "⏳" if t['status'] == 'in_progress' else "🏆"
                    
                    if st.button(f"{status_icon} {t['id']}: {t['title']}", disabled=(t['status'] == 'locked'), key=f"btn_{t['id']}", use_container_width=True):
                        st.session_state.active_topic_id = t['id']
                        with st.spinner(f"Generating {t['title']} challenge..."):
                            generate_challenge(category=f"Phase {t['phase']}", difficulty="Curriculum", target_module=None, curriculum_focus=t['focus'])
                            save_session_to_db("") 
                            st.toast(f"Started {t['title']}!", icon="🎯")
                            
    elif setup_mode == "Manual Hardcoding":
        st.session_state.active_topic_id = None 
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
    else:
        st.session_state.active_topic_id = None
        user_concern = st.text_area("Tell the Agent what you want to practice:", placeholder="e.g., I keep messing up mapping data between tables...")
        if st.button("Analyze & Generate", type="primary", use_container_width=True):
            if not user_concern:
                st.warning("Please type your concern first.")
            else:
                with st.spinner("Analyzing concern and drafting your challenge..."):
                    generate_challenge_from_chat(user_concern)
                    save_session_to_db("") 
                    st.toast("Custom challenge generated!", icon="🤖")
                    
    st.divider()
    
    st.header("📂 Load Saved Session")
    in_progress = get_in_progress_sessions()
    if in_progress:
        session_options = {f"{s['category']} ({s['difficulty']}) - {s['created_at'][:10]}": s['id'] for s in in_progress}
        selected_session_label = st.selectbox("Select a session to resume", options=list(session_options.keys()))
        if st.button("Load Session", use_container_width=True):
            load_session_from_db(session_options[selected_session_label])
            st.rerun()
    else:
        st.caption("No active sessions found.")

# --- MAIN WORKSPACE ---
if not st.session_state.challenge:
    st.info("👈 **Welcome!** Select a topic from the Data Analyst Curriculum in the sidebar to begin your journey.")
else:
    main_tab1, main_tab2 = st.tabs(["💻 Active Workspace", "📊 Skill Profile & Curriculum Progress"])
    
    with main_tab1:
        if st.session_state.active_topic_id:
            st.caption(f"**Curriculum Track Active:** Topic `{st.session_state.active_topic_id}`")
            
        with st.expander("📖 **Current Challenge Details**", expanded=True):
            st.info(st.session_state.challenge)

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
            key="python_fluency_editor"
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
                st.toast("Session saved successfully!", icon="💾")

        with btn_col4:
            if st.button("Submit for Review 🚀", type="primary", use_container_width=True):
                if not user_code or user_code.strip() == "":
                    st.toast("Please write some code before submitting.", icon="⚠️")
                else:
                    with st.spinner("Reviewing and scoring your code..."):
                        score = evaluate_code(user_code)
                        
                        if st.session_state.active_topic_id:
                            update_topic_progress(st.session_state.active_topic_id, score)
                            st.toast(f"Review complete! Score: {score}/100", icon="✅")
                        else:
                            st.toast("Review complete! Task marked as completed.", icon="✅")
                            
                        save_session_to_db(user_code, status="completed", feedback=st.session_state.feedback)
                        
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
                st.success(st.session_state.feedback)
            else:
                st.caption("Hit 'Submit for Review' to get feedback on your code fluency.")

    with main_tab2:
        st.header("📊 Your Skill Profile")
        
        st.subheader("Curriculum Mastery")
        curriculum_data = get_curriculum_data()
        
        total_topics = len(curriculum_data)
        mastered_topics = len([t for t in curriculum_data if t['status'] == 'mastered'])
        progress_pct = int((mastered_topics / total_topics) * 100) if total_topics > 0 else 0
        
        st.progress(progress_pct / 100, text=f"{progress_pct}% Data Analyst Curriculum Completed ({mastered_topics}/{total_topics})")
        
        st.divider()
        st.subheader("Ad-Hoc Practice Metrics")
        profile_data = get_skill_profile()
        if profile_data:
            categories = {}
            for row in profile_data:
                cat = row['category']
                diff = row['difficulty']
                if cat not in categories:
                    categories[cat] = {"Beginner": 0, "Intermediate": 0, "Advanced": 0, "Adaptive": 0, "Curriculum": 0}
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
                col4.metric("Curriculum/Adaptive", diffs.get("Curriculum", 0) + diffs.get("Adaptive", 0))
                st.divider()
        else:
            st.info("No completed tasks yet. Submit a challenge for review to start building your profile!")
