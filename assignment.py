# Import SQLite to store assignments
import sqlite3

# Import Flask for the web application
from flask import Flask, render_template, request, redirect

app = Flask(__name__)


# Create the database and assignments table
def create_database():
    connection = sqlite3.connect('assignments.db')
    cursor = connection.cursor()

    cursor.execute('''CREATE TABLE IF NOT EXISTS assignments
                      (id INTEGER PRIMARY KEY AUTOINCREMENT,
                       assignment TEXT NOT NULL,
                       course TEXT NOT NULL,
                       deadline TEXT NOT NULL,
                       priority TEXT NOT NULL,
                       status TEXT DEFAULT 'pending')
                   ''')

    connection.commit()
    connection.close()


# Display the home page
@app.route('/')
def home():
    connection = sqlite3.connect('assignments.db')
    cursor = connection.cursor()

    cursor.execute("SELECT * FROM assignments")
    assignments = cursor.fetchall()

    connection.close()

    return render_template('index.html', assignments=assignments)


# Add an assignment to the database
@app.route('/add', methods=['POST'])
def add_assignment():

    assignment_name = request.form['assignmentInput']
    course_name = request.form['courseInput']
    due_date = request.form['dueDateInput']
    priority = request.form['priorityInput']

    connection = sqlite3.connect('assignments.db')
    cursor = connection.cursor()

    cursor.execute("""
        INSERT INTO assignments
        (assignment, course, deadline, priority)
        VALUES (?, ?, ?, ?)
    """, (assignment_name, course_name, due_date, priority))

    connection.commit()
    connection.close()

    return redirect('/')

@app.route('/complete/<int:id>', methods=['POST'])
def complete_assignment(id):
    connection = sqlite3.connect('assignments.db')
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE assignments
        SET status = 'completed'
        WHERE id = ?
    """, (id,))

    connection.commit()
    connection.close()

    return redirect('/')

def delete_assignment(id):
    connection = sqlite3.connect('assignments.db')
    cursor = connection.cursor()

    cursor.execute("""
        DELETE FROM assignments
        WHERE id = ?
    """, (id,))

    connection.commit()
    connection.close()

    return redirect('/')

# Start the application
if __name__ == '__main__':
    create_database()
    app.run(debug=True)