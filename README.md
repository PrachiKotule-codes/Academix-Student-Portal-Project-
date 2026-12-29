# Academix

Academix is our college project. It is a website for teachers and students
of 11th and 12th standard.

Normally, marks only tell us how much a student scored. They do not tell us
what the student actually did not understand. Academix tries to solve this
problem.

## What does it do?

There are two types of work in Academix:

1. **Homework** - Homework has no marks. The teacher only gets a review
   and analysis. It shows which concepts the student understood, which
   concepts are missing, and which topics are weak.
2. **Exam** - Exams have marks. The teacher gets the marks report and
   also the same analysis, like weak topics and common mistakes.

The flow is simple:

Teacher gives homework or exam -> student submits answers -> AI checks the
answers and gives suggestions -> teacher reviews and approves -> student
sees the feedback -> teacher gets a revision plan for weak topics.

One important rule in our project: AI only gives suggestions. The final
decision is always taken by the teacher.

## Main features

- Separate login for admin, teacher and student
- Teacher dashboard and student dashboard
- Create homework and exams with topic-wise questions
- Students can save draft and submit answers
- AI review of answers with covered and missing concepts
- Teacher approval before feedback is shown to students
- Class analysis - weak topics and common mistakes
- Exam marks report with total, percentage and rank
- Revision plan for weak topics
- Study material library
- Doubt section for students

## Technology used

- Python and Django for backend
- SQLite database
- HTML, CSS and JavaScript for frontend
- Gemini API for AI review (optional)

If the Gemini API key is not added, the project still works with a simple
keyword matching method. So the demo will not stop because of internet or
API problems.

## How to run this project

First install Python. Then open the project folder in VS Code and open
the terminal. Run these commands one by one:

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Then open this link in the browser:

```
http://127.0.0.1:8000
```

We use real data in this project. The admin creates classes, subjects,
teachers and students from the admin panel, and then teachers can start
giving homework and exams.

To stop the server, press `Ctrl + C` in the terminal.

## Our team

- Prachi Kotule (Team Leader) - backend, AI review and analysis part
- Rohan Koli - frontend design, resources and doubt section

Team Technet, Group 99
FY MCA, Division B, MES IMCC Pune
