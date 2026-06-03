"""
Backend API for constructing the Memory Knowledge Graph.
Pulls from SQLite (relational data) and ChromaDB (unstructured memory).
"""
import json
from typing import Dict, Any, List

from career_tracker.services import _get_db
from career_tracker.memory.store import get_memory_store, _ALL_COLLECTIONS

def build_knowledge_graph() -> Dict[str, Any]:
    nodes = []
    links = []
    
    # 1. Root Node
    root_id = "user_root"
    nodes.append({
        "id": root_id, 
        "name": "You", 
        "val": 20, 
        "type": "User", 
        "color": "#6366f1",
        "details": "Central Agent Core"
    })
    
    db = _get_db()
    
    # 2. Extract User Profile (Skills, Experience, Education)
    try:
        profile_rows = db.execute("SELECT * FROM user_profiles ORDER BY id DESC LIMIT 1")
        if profile_rows:
            p = profile_rows[0]
            # Skills
            skills_str = p.get("skills_str") or ""
            skills = [s.strip() for s in skills_str.split(",") if s.strip()]
            for s in skills:
                skill_id = f"skill_{s}"
                nodes.append({
                    "id": skill_id,
                    "name": s,
                    "val": 5,
                    "type": "Skill",
                    "color": "#2dd4bf", # Teal
                    "details": f"Skill: {s}"
                })
                links.append({"source": root_id, "target": skill_id})
                
            # Experience
            exp_raw = p.get("experience_json") or "[]"
            try:
                experiences = json.loads(exp_raw) if isinstance(exp_raw, str) else []
                for idx, exp in enumerate(experiences):
                    exp_id = f"exp_{idx}"
                    company = exp.get("company", "Unknown")
                    role = exp.get("role", "Role")
                    nodes.append({
                        "id": exp_id,
                        "name": f"{role} at {company}",
                        "val": 8,
                        "type": "Experience",
                        "color": "#a855f7", # Purple
                        "details": exp.get("description", "")
                    })
                    links.append({"source": root_id, "target": exp_id})
            except Exception:
                pass
                
            # Education
            edu_raw = p.get("education_json") or "[]"
            try:
                educations = json.loads(edu_raw) if isinstance(edu_raw, str) else []
                for idx, edu in enumerate(educations):
                    edu_id = f"edu_{idx}"
                    nodes.append({
                        "id": edu_id,
                        "name": edu.get("institution", "University"),
                        "val": 6,
                        "type": "Education",
                        "color": "#f59e0b", # Amber
                        "details": f"{edu.get('degree', '')} in {edu.get('field', '')}"
                    })
                    links.append({"source": root_id, "target": edu_id})
            except Exception:
                pass
    except Exception as e:
        print("Error pulling profile:", e)

    # 3. Extract Job Applications & Recruiters
    try:
        app_rows = db.execute("SELECT id, company, role, status FROM applications")
        for app in app_rows:
            app_id = f"app_{app['id']}"
            nodes.append({
                "id": app_id,
                "name": f"{app['role']} @ {app['company']}",
                "val": 7,
                "type": "Job Application",
                "color": "#ec4899", # Pink
                "details": f"Status: {app.get('status', 'Unknown')}"
            })
            links.append({"source": root_id, "target": app_id})
            
        rec_rows = db.execute("SELECT id, name, company FROM recruiters")
        for rec in rec_rows:
            rec_id = f"rec_{rec['id']}"
            nodes.append({
                "id": rec_id,
                "name": rec['name'],
                "val": 6,
                "type": "Recruiter",
                "color": "#3b82f6", # Blue
                "details": f"Recruiter at {rec.get('company', '')}"
            })
            # Find associated applications to link
            app_match = [a for a in app_rows if a['company'] == rec['company']]
            if app_match:
                for match in app_match:
                    links.append({"source": f"app_{match['id']}", "target": rec_id})
            else:
                links.append({"source": root_id, "target": rec_id})
    except Exception as e:
        print("Error pulling apps:", e)

    # 4. Extract ChromaDB Memory Collections
    store = get_memory_store()
    for coll_name in _ALL_COLLECTIONS:
        try:
            coll = store._get_collection(coll_name)
            data = coll.get()
            
            # Create a cluster hub for this collection
            hub_id = f"hub_{coll_name}"
            nodes.append({
                "id": hub_id,
                "name": coll_name.replace("_", " ").title(),
                "val": 10,
                "type": "Memory Cluster",
                "color": "#f43f5e", # Rose
                "details": f"Memory Collection: {coll_name}"
            })
            links.append({"source": root_id, "target": hub_id})
            
            if data and data.get("ids"):
                for i in range(len(data["ids"])):
                    mem_id = data["ids"][i]
                    content = data["documents"][i] if "documents" in data and data["documents"] else "No content"
                    nodes.append({
                        "id": f"mem_{mem_id}",
                        "name": "Memory Fragment",
                        "val": 4,
                        "type": "Memory Fragment",
                        "color": "#10b981", # Emerald
                        "details": content
                    })
                    links.append({"source": hub_id, "target": f"mem_{mem_id}"})
        except Exception as e:
            print(f"Error pulling chroma collection {coll_name}:", e)
            
    return {"nodes": nodes, "links": links}
