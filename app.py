# version 1
import streamlit as st
import os
import sys
import io
import traceback
from groq import Groq
from streamlit_ace import st_ace

# Ensure your GROQ_API_KEY is set in your environment variables or Streamlit secrets
# Example: export GROQ_API_KEY="your_api_key_here"

st.set_page_config(page_title="Python Fluency Trainer", page_icon="🐍", layout="wide")

# Initialize Groq client
if "GROQ_API_KEY" in st.secrets:
    client = Groq(api_key=st.secrets["GROQ_API_KEY"])
else:
    client = Groq(api_key=os.environ.get("GROQ_API_KEY"))

# Initialize session state variables
if "challenge" not in st.session_state:
    st.session_state.challenge = ""
if "feedback" not in st.session_state:
    st.session_state.feedback = ""
if "hint" not in st.session_state:
    st.session_state.hint = ""
if "run_output" not in st.session_state:
    st.session_state.run_output = None
if "run_error" not in st.session_state:
    st.session_state.run_error = None

def execute_user_code(code_string):
    """Executes the user code and captures the terminal output."""
    old_stdout = sys.stdout
    redirected_output = sys.stdout = io.StringIO()
    try:
        # Execute the code in an isolated dictionary to prevent messing with Streamlit's global state
        exec(code_string, {})
        output = redirected_output.getvalue()
        return output, None
    except Exception as e:
        # Capture the error traceback if the code breaks
        error_msg = traceback.format_exc()
        return redirected_output.getvalue(), error_msg
    finally:
        # Always restore the standard output back to normal
        sys.stdout = old_stdout

def generate_challenge(category, difficulty, target_module):
    prompt = f"""
    You are an expert Python coding instructor. Generate a practical, real-world Python coding challenge.
    Category: {category}
    Difficulty: {difficulty}
    Target Module/Concept: {target_module if target_module else 'Any appropriate module for the category'}
    
    The challenge should specifically require the user to utilize the Target Module/Concept if one is provided.
    The challenge should test python fluency (e.g., using Pythonic idioms, list comprehensions, or Pandas vectorization if applicable).
    Do NOT provide the solution. Only provide:
    1. The Scenario
    2. The Goal
    3. The Expected Input/Output format
    """
    
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        max_tokens=500
    )
    st.session_state.challenge = response.choices[0].message.content
    # Reset states when a new challenge is generated
    st.session_state.feedback = ""
    st.session_state.hint = ""
    st.session_state.run_output = None
    st.session_state.run_error = None

def generate_challenge_from_chat(user_concern):
    prompt = f"""
    You are an expert Python coding instructor and an intelligent agent.
    The user has expressed the following concern or area they want to practice:
    "{user_concern}"
    
    First, identify the appropriate Python concept, module, and difficulty based on this concern.
    Then, generate a practical, real-world Python coding challenge to help them practice.
    The challenge should test python fluency (e.g., using Pythonic idioms, Pandas vectorization, etc.).
    Do NOT provide the solution. Only provide:
    1. The Scenario (including the module/concept you selected for them)
    2. The Goal
    3. The Expected Input/Output format
    """
    
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        max_tokens=500
    )
    st.session_state.challenge = response.choices[0].message.content
    # Reset states when a new challenge is generated
    st.session_state.feedback = ""
    st.session_state.hint = ""
    st.session_state.run_output = None
    st.session_state.run_error = None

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
    
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.6,
        max_tokens=300
    )
    st.session_state.hint = response.choices[0].message.content

def evaluate_code(user_code):
    prompt = f"""
    You are a senior Python Data Analyst reviewing a junior's code.
    Here is the original challenge:
    {st.session_state.challenge}
    
    Here is the user's submitted Python code:
    ```python
    {user_code}
    ```
    
    Please evaluate this code based on:
    1. Correctness: Does it actually solve the problem?
    2. Fluency: Is it Pythonic? (Are they utilizing the right libraries effectively, avoiding unnecessary loops, using built-ins?)
    3. Readability & Elegance: Is the code clean and well-structured?
    
    Provide constructive feedback, and then provide your optimized, highly fluent version of the code.
    """
    
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4,
        max_tokens=800
    )
    st.session_state.feedback = response.choices[0].message.content

# UI Layout
st.title("🐍 Python Fluency Trainer")
st.markdown("Bridge the gap between syntax knowledge and real-world execution.")

col1, col2 = st.columns([1, 2])

with col1:
    st.header("1. Setup Challenge")
    
    setup_mode = st.radio("Setup Method", ["Chat Agent", "Manual Hardcoding"])
    
    if setup_mode == "Manual Hardcoding":
        category = st.selectbox("Select Domain", [
            "Data Manipulation (Pandas)", 
            "Financial Analytics & Modeling", 
            "Data Visualization",
            "Automation & OS Scripting",
            "API Data Fetching"
        ])
        
        target_module = st.text_input("Target Module / Library (Optional)", placeholder="e.g., pandas.groupby, yfinance, datetime")
        
        difficulty = st.select_slider("Difficulty", options=["Beginner", "Intermediate", "Advanced"])
        
        if st.button("Generate Challenge", type="primary"):
            with st.spinner("Drafting your challenge..."):
                generate_challenge(category, difficulty, target_module)
    else:
        user_concern = st.text_area("Tell the Agent what you want to practice:", placeholder="e.g., I keep messing up mapping data between tables, or I want to practice building Monte Carlo simulations.")
        
        if st.button("Analyze & Generate Challenge", type="primary"):
            if not user_concern:
                st.warning("Please type your concern first.")
            else:
                with st.spinner("Analyzing concern and drafting your challenge..."):
                    generate_challenge_from_chat(user_concern)
            
    if st.session_state.challenge:
        st.markdown("### Your Challenge:")
        st.info(st.session_state.challenge)

with col2:
    st.header("2. Write & Evaluate")
    
    st.markdown("##### Write your Python code below:")
    user_code = st_ace(
        placeholder="# Write your solution here...\n# Hint: Think about readability and vectorization.",
        language="python",
        theme="monokai",
        keybinding="vscode",
        font_size=14,
        tab_size=4,
        height=400,
        auto_update=True, 
        key="python_fluency_editor"
    )
    
    # Action layout buttons side by side
    btn_col1, btn_col2, btn_col3 = st.columns([1, 1, 1])
    
    with btn_col1:
        if st.button("▶️ Run Code", use_container_width=True):
            if not user_code or user_code.strip() == "":
                st.warning("Please write some code before running.")
            else:
                st.session_state.run_output, st.session_state.run_error = execute_user_code(user_code)

    with btn_col2:
        if st.button("Submit for Review", type="primary", use_container_width=True):
            if not st.session_state.challenge:
                st.error("Please generate a challenge first!")
            elif not user_code or user_code.strip() == "":
                st.warning("Please write some code before submitting.")
            else:
                with st.spinner("Reviewing your code..."):
                    evaluate_code(user_code)
                    
    with btn_col3:
        if st.button("Get a Hint 🤔", use_container_width=True):
            if not st.session_state.challenge:
                st.error("Please generate a challenge first!")
            elif not user_code or user_code.strip() == "":
                st.warning("Please write some code before asking for a hint so I know where you are stuck.")
            else:
                with st.spinner("Analyzing your workspace for a hint..."):
                    generate_hint(user_code)
                    
    # Display Terminal Output
    if st.session_state.run_output is not None or st.session_state.run_error is not None:
        st.markdown("### Terminal Output:")
        if st.session_state.run_output:
            st.code(st.session_state.run_output, language="text")
        if st.session_state.run_error:
            st.error("Runtime Error:")
            st.code(st.session_state.run_error, language="python")

    # Display AI Feedback
    if st.session_state.hint:
        st.markdown("### Workspace Hint:")
        st.warning(st.session_state.hint)
                
    if st.session_state.feedback:
        st.markdown("### Senior Dev Feedback:")
        st.success(st.session_state.feedback)
