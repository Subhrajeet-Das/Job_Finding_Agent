"""Candidate profiles. Keep real candidate facts verified and demo profiles isolated."""
from pathlib import Path

CANDIDATE_ROLES = {
    "python_data_bi_junior": {
        "primary_role": "Junior Python / Data Analytics Developer",
        "search_roles": [
            "Junior Python Developer",
            "Entry Level Python Developer",
            "Associate Python Developer",
            "Python Developer",
            "Python Backend Developer",
            "FastAPI Developer",
            "Python Automation Developer",
            "Junior Data Analyst",
            "Data Analyst",
            "Junior Power BI Analyst",
            "Power BI Analyst",
            "Junior Power BI Developer",
            "Power BI Developer",
            "BI Analyst",
            "Business Intelligence Analyst",
            "Reporting Analyst",
        ],
        "role_groups": {
            "1": {
                "label": "Python & Backend Development",
                "search_terms": ["python developer"],
                "search_roles": [
                    "Junior Python Developer", "Entry Level Python Developer", "Associate Python Developer",
                    "Python Developer", "Python Backend Developer", "FastAPI Developer",
                    "Python Automation Developer",
                ],
            },
            "2": {
                "label": "Data Analytics & Power BI",
                "search_terms": ["data analyst", "power bi"],
                "search_roles": [
                    "Junior Data Analyst", "Data Analyst", "Junior Power BI Analyst", "Power BI Analyst",
                    "Junior Power BI Developer", "Power BI Developer", "BI Analyst",
                    "Business Intelligence Analyst", "Reporting Analyst",
                ],
            },
            "3": {
                "label": "Java, Spring Boot & Full Stack",
                "search_terms": ["java spring boot", "react typescript"],
                "search_roles": [
                    "Junior Java Developer", "Associate Java Developer", "Java Developer",
                    "Java Backend Developer", "Spring Boot Developer", "Junior Full Stack Developer",
                    "Full Stack Developer", "React Developer", "TypeScript Developer",
                ],
            },
        },
        "exclusion_keywords": ["hotlist", "on my bench", "candidate available", "marketing my consultant"],
    },
    "senior_python_demo": {
        "primary_role": "Senior Python / Data & BI Engineer (DEMO ONLY)",
        "search_roles": [
            "Senior Python Developer",
            "Senior Python Backend Developer",
            "Senior Data Engineer",
            "Senior Data Analyst",
            "Senior Power BI Developer",
            "Senior BI Analyst",
            "Senior Analytics Engineer",
            "Senior Python ETL Developer",
        ],
        "exclusion_keywords": ["hotlist", "on my bench", "candidate available", "marketing my consultant"],
    },
}

ROOT = Path(__file__).resolve().parent

CLIENTS = {
    "subhrajeet_das": {
        "name": "Subhrajeet Das",
        "email": "subhrajeetdas824@gmail.com",
        "phone": "+91-8249386305",
        "location": "Bhubaneswar, Odisha, India",
        "linkedin": "https://linkedin.com/in/subhrajeet-das-09836b362",
        "github": "https://github.com/Subhrajeet-Das",
        "primary_role": "Junior Python / Data Analytics Developer",
        "role_config": "python_data_bi_junior",
        "experience_level": "Junior / Associate; project-based",
        "professional_experience_years_verified": None,
        "experience": (
            "Project-based development experience building Python applications, data-analysis "
            "workflows, backend APIs and applied-AI tools. No professional employment duration is claimed."
        ),
        "verified_skills": [
            "Python", "Pandas", "SQL", "PostgreSQL", "FastAPI", "REST APIs",
            "Power BI fundamentals", "DAX fundamentals", "Plotly", "Java",
            "Spring Boot", "React", "TypeScript", "Git",
        ],
        "resume_candidates": [
            "clients/resumes/Subhrajeet_Das_Python_Data_Analyst_CV.docx",
            "clients/resumes/Subhrajeet_Das_Python_Data_Analyst_CV.pdf",
        ],
        # Optional: a different CV per role group (1=Python/Backend, 2=Data/BI, 3=Java/Full Stack).
        # Add files to clients/resumes/ and list them here; groups left out use the default CV above.
        "role_resumes": {
            # "1": "clients/resumes/Subhrajeet_Das_Python_Developer_CV.docx",
            # "2": "clients/resumes/Subhrajeet_Das_Python_Data_Analyst_CV.docx",
            # "3": "clients/resumes/Subhrajeet_Das_Java_FullStack_CV.docx",
        },
        "demo_only": False,
        "profile_mode": "REAL CANDIDATE - VERIFY ALL DETAILS",
        "live_outreach_approved": False,
        "us_work_authorization_verified": False,
        "work_authorization": "Not provided / not verified",
    },
    "demo_senior_python": {
        "name": "Alex Morgan [FICTIONAL DEMO ONLY]",
        "email": "alex.morgan@example.invalid",
        "phone": "+1-202-555-0147",
        "location": "Austin, TX, USA (fictional demo location)",
        "linkedin": "",
        "github": "",
        "primary_role": "Senior Python / Data & BI Engineer (DEMO ONLY)",
        "role_config": "senior_python_demo",
        "experience_level": "Senior; 9 fictional years (DEMO ONLY)",
        "professional_experience_years_verified": None,
        "demo_experience_years": 9,
        "experience": "Nine fictional years, 2017-2026. Entire work history and credentials are synthetic QA data.",
        "verified_skills": [
            "Python", "Pandas", "NumPy", "SQL", "PostgreSQL", "FastAPI",
            "REST APIs", "ETL", "Power BI", "DAX", "Tableau", "Airflow",
            "dbt", "AWS", "Azure", "Docker", "Kubernetes", "Git", "CI/CD",
            "Data Modelling", "Data Warehousing", "Data Quality",
        ],
        "resume_candidates": [
            "clients/resumes/DEMO_ONLY_Alex_Morgan_9_Year_US_Citizen_Sample_CV.docx",
            "clients/resumes/DEMO_ONLY_Alex_Morgan_9_Year_US_Citizen_Sample_CV.pdf",
        ],
        "demo_only": True,
        "profile_mode": "DEMO ONLY - FICTIONAL QA PROFILE",
        "demo_us_citizen": True,
        "work_authorization": "US Citizen (FICTIONAL TEST VALUE ONLY)",
        "live_outreach_approved": False,
        "us_work_authorization_verified": False,
    },
}
