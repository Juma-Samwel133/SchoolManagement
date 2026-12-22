# School Management Platform

The project is being built phase by phase for Kenyan schools, with configurable school details and a multi-school data model.

## Stack

- Django 5.2
- PostgreSQL-ready settings
- Django REST Framework
- SQLite fallback for local development and tests
- Responsive server-rendered pages
- Django session authentication for the web app and short-lived JWT access tokens for API clients
- Role-based school memberships and school-scoped API authorization

## Quick start

1. Activate the project virtual environment.
2. Install dependencies:
   `python -m pip install -r requirements.txt`
3. Run migrations:
   `python manage.py migrate`
4. Start the local server:
   `python manage.py runserver`

Local development uses SQLite by default and does not require Docker or a `.env` file. To use the Docker Compose setup instead, copy `.env.example` to `.env` and set a strong `SECRET_KEY` and `DB_PASSWORD` before starting the services.

On Windows, run:

```
powershell -ExecutionPolicy Bypass -File .\run-local.ps1
```

The launcher applies migrations, checks the Django configuration, and starts the server. If port 8000 is occupied, choose another port with `-Port 8010`. To run the commands manually, activate `.venv`, run `python manage.py migrate`, then `python manage.py runserver 127.0.0.1:8000`.

Open `http://localhost:8000/`. The public database health check is at `http://localhost:8000/api/v1/health/`.

Create a platform superuser with `python manage.py createsuperuser`. The built-in admin is available at `/admin/`.

## Database configuration

By default, the project uses SQLite for local development. To switch to PostgreSQL, update the environment variables in `.env` or set them in the shell before starting the app.

For local development with Docker Desktop, set the following values in `.env`:

```
USE_SQLITE=False
DB_NAME=school_management
DB_USER=postgres
DB_PASSWORD=choose-a-local-password
DB_HOST=localhost
DB_PORT=5432
DB_CONN_MAX_AGE=60
```

Then start PostgreSQL and apply migrations:

```
docker compose up -d db
python manage.py migrate
python manage.py check
```

The Compose database binds only to localhost and requires `DB_PASSWORD`; credentials are not hard-coded in the Compose file. `DB_SSLMODE` can be set for managed PostgreSQL providers that require TLS. The application rejects incomplete PostgreSQL settings instead of silently falling back to SQLite.

SQLite remains the default. Do not set `USE_SQLITE=False` until PostgreSQL is running and the connection settings are configured.

## Run the full stack with Docker Compose

1. Copy `.env.example` to `.env`, generate a strong `SECRET_KEY`, and set a local `DB_PASSWORD`.
2. Keep `APP_DEBUG=True` and `APP_SECURE_SSL_REDIRECT=False` for plain-HTTP local use. Set `APP_PORT` to choose the host port.
3. Build and start the database and Django application:

```
docker compose up --build
```

The app waits for PostgreSQL, applies migrations, and starts Gunicorn on port 8000 inside the container. Compose publishes it on localhost at `http://localhost:${APP_PORT:-8000}`. Static files are collected into the image and served by WhiteNoise; uploaded media persists in the `media_data` volume. The container health check verifies that Gunicorn is accepting connections, while PostgreSQL has a separate readiness check. The app also exposes `/api/v1/health/` for an HTTP database health probe.

By default, the console email backend prints password setup and reset messages in the app logs. To deliver email through SMTP, set `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, and `DEFAULT_FROM_EMAIL` in `.env`. Use `EMAIL_USE_TLS=True` for typical port 587 configurations or `EMAIL_USE_SSL=True` for port 465; do not enable both. Keep credentials in `.env` or a deployment secret manager.

For production, set `APP_DEBUG=False`, `APP_SECURE_SSL_REDIRECT=True`, a production `ALLOWED_HOSTS`, and production SMTP settings. Terminate HTTPS at a trusted reverse proxy and configure `CSRF_TRUSTED_ORIGINS` and proxy SSL detection to match that deployment. Do not expose the app directly to the internet without a properly configured HTTPS reverse proxy.

## Production deployment checklist

- Set a unique, high-entropy `SECRET_KEY`; never use the example value.
- Set `DEBUG=False` and explicitly configure `ALLOWED_HOSTS`.
- Set `USE_SQLITE=False` and provide PostgreSQL credentials; use `DB_SSLMODE=require` when required by the database provider.
- Set `CSRF_TRUSTED_ORIGINS` to the exact HTTPS origins serving the application.
- Keep `SECURE_SSL_REDIRECT=True` and HTTPS cookies enabled. HSTS defaults to one year when `DEBUG=False`; only enable subdomain coverage or preload if every applicable domain is HTTPS-ready.
- Set `TRUST_PROXY_SSL_HEADER=True` only when the trusted reverse proxy reliably sets `X-Forwarded-Proto`.
- Configure production SMTP email delivery and persistent backups for both database and uploaded media.
- Run `python manage.py check --deploy`, `python manage.py migrate`, and `python manage.py collectstatic` as part of deployment.
- The Compose app image runs as a non-root user, uses Gunicorn and WhiteNoise, waits for a healthy PostgreSQL service, applies migrations at startup, and persists uploads separately.

The local environment has the Psycopg driver installed, but Docker and `psql` are not available here; a live PostgreSQL connection could not be exercised in this environment.

## Phase 1 foundation

- School onboarding creates the school and its first administrator transactionally.
- Public account registration cannot choose an administrator or super-administrator role.
- Login, logout, profile updates, password change, and password reset flows use Django's secure password hashing and session/CSRF protections.
- Users can request signed, expiring email-verification links; changing an email address resets its verification status.
- Users can review their active sign-ins and revoke other sessions without ending the current session.
- School memberships scope dashboard and API access; school settings require a manager role.
- School creation, profile changes, login, and logout are written to the audit log.
- REST endpoints: `GET /api/v1/health/` and authenticated `GET /api/v1/schools/`.
- Mobile/API clients can obtain tokens at `POST /api/v1/auth/token/` and refresh at `POST /api/v1/auth/token/refresh/`; access tokens expire after 10 minutes and token requests are throttled.
- Optional SMS verification, two-factor authentication, and mobile push require a configured provider and are not represented as active features.
- The school dashboard shows active student and teacher records, active membership totals, and manager-only admissions and attendance actions to review.
- Dashboard and navbar navigation adapt to manager, teacher, and guardian roles; teachers are not shown fee-management shortcuts they cannot access.

## Phase 2 student and school structure

- Student records, guardians, guardian links, enrollment history, and status history are scoped to a school.
- Student details show profile photographs and school-scoped academic history; changing class closes the prior enrollment and preserves its history.
- Staff accounts are connected to teacher profiles and active school memberships.
- Teacher profiles accept validated photographs, with a 5 MB upload limit and school-scoped display.
- Classes, streams, subjects, and teacher assignments enforce same-school relationships.
- School managers can manage records; teachers see only assigned students, and medical information plus guardian contact details remain manager-only.
- Managers can replace a student's primary guardian without leaving multiple primary links.
- Student and staff changes are covered by focused access-control and workflow tests.

## Phase 3 academic calendar and assessments

- School managers create academic years and terms; a single current year is maintained through the management workflow.
- Terms must fit within their academic year. Exams are scoped to a term, class, and subject assigned to that class.
- Managers and the assigned subject teacher can record and correct marks for students enrolled in the class on the exam date.
- Teachers can submit a complete class set of marks for manager review; managers can approve submissions or return them with correction notes.
- Submitted marks are locked from teacher edits, and only approved results appear in the guardian portal. Manager corrections reset approval.
- Mark scores are validated against the exam maximum, and academic pages follow active school membership and teacher-assignment access.

## Academic analytics

- Managers can review school-level performance trends and student, class, and subject comparisons; filters are available for academic year, class, subject, and student.
- Teachers see analytics only for classes and subjects they are actively assigned to.
- Analytics include approved marks only and display aggregate averages, student coverage, exam counts, and term trends without external chart services.

## Phase 4 attendance

- Managers and active teachers assigned to a class can record and update one daily register per class.
- The register includes only students enrolled in that class on the selected date and requires a status for every student.
- Attendance statuses are present, absent, late, and excused; notes and the user who recorded each entry are retained.
- School membership, class assignment, enrollment dates, and same-school boundaries are enforced and audit logged.

## Phase 5 academic reports

- Managers configure school-specific grade labels and percentage thresholds; each configured scale starts with a 0% baseline.
- Exam reports include every student enrolled in the class on the exam date, show missing marks, and calculate the average over marked students.
- Reports display each student's score, percentage, configured grade, remarks, and grade distribution, with a browser print layout.
- Teachers can view reports only for exams within their active subject assignments.
- Term report cards summarize approved assessment results by subject, calculate the overall grade, and include recorded term attendance.
- School managers and the student's class teacher can add an audited term comment; linked guardians and authorized school staff can view only their permitted student's report card.
- Report cards are print-ready and can be saved as PDF through the browser's print dialog.

## Phase 6 fees

- Fee items are scheduled per class and academic term in Kenyan shillings (KES).
- Managers generate term invoices from students with an enrollment overlapping the selected term; repeated generation does not duplicate invoices or change saved invoice amounts.
- Invoices retain a snapshot of scheduled line items and calculate total, paid, balance, and payment status.
- Managers record partial or full cash, bank transfer, mobile money, and cheque payments; receipts have unique references and overpayments are rejected.
- Printable payment receipts are available to school managers and guardians linked to the invoiced student; finance access remains school-scoped.
- Managers can filter financial reports by term, class, receipt date range, and channel, compare class balances and channel collections, and export a spreadsheet-safe CSV.
- Mobile-money entries are manual records only. Official M-Pesa initiation and callback verification remain disabled until a provider account, credentials, and verified callback configuration are supplied.
- Fee schedules, invoices, and payments are restricted to school managers and written to the audit log.

## Phase 7 PostgreSQL and deployment configuration

- Production mode requires a non-placeholder secret key and explicitly configured allowed hosts.
- PostgreSQL mode requires database name, user, password, host, and port; optional connection pooling and SSL mode are configurable.
- Compose credentials are environment-driven, and the database port is bound to localhost.
- HTTPS redirect, secure cookies, HSTS, trusted CSRF origins, and trusted-proxy SSL detection are configurable with production-safe defaults.

## Phase 8 class timetables

- Managers create, edit, and remove weekly class-subject lessons.
- Timetable entries use the existing class-subject teacher assignment and enforce positive time ranges.
- Overlapping class, teacher, and room bookings on the same weekday are rejected; back-to-back lessons are allowed.
- Teachers can view only their own scheduled lessons, while managers can view and manage school schedules.

## Phase 9 admissions and enrollment

- Applicants can submit a school-scoped application and use its private UUID reference to check status without revealing contact details.
- School managers review applications, request further review, reject, or accept them.
- Acceptance atomically creates the student, class enrollment, primary guardian, and decision audit entry.
- Admission numbers, class capacity, stream selection, school boundaries, and duplicate final decisions are validated.

## Phase 10 guardian accounts and portal

- School managers enable guardian accounts only for an existing guardian record with an email address; matching is by email and non-parent accounts are never linked.
- New accounts receive a password setup email; local development uses Django's console email backend by default, and delivery failures are logged and shown to the manager.
- Parent accounts land on the authenticated family portal, which lists only students explicitly linked to their guardian profiles with update access enabled.
- Guardians can view linked students' enrollment history, attendance summaries and recent entries, and exam results with an average percentage; student medical information and other families' records are excluded.
- SMTP delivery is configured through environment variables; the SMTP backend requires a host, email ports and timeouts are validated, and TLS and SSL cannot be enabled together.

## Phase 11 library management

- School managers and users with an active librarian membership can manage the school-scoped catalog and loan register.
- Catalog entries include title, author, optional ISBN/category, and a positive copy count; ISBNs are unique within each school.
- Librarians issue books to active students in their own school, with due dates and inventory limits enforced transactionally.
- Open loans cannot be duplicated for the same student and book; returns record the staff account and date, and overdue loans are highlighted.
- Library changes are audit logged and teacher/student accounts cannot access management pages.

## Phase 12 school-to-family announcements

- School managers publish, archive, and republish notices for guardian accounts linked to that school.
- Parent portal notices are limited to published announcements from schools with an explicit linked student relationship and update permission.
- Announcements remain in the portal inbox; no email or external notification is sent by this feature.
- Announcement management and publishing changes are school-scoped and written to the audit log.

## Phase 13 school transport

- School managers create routes with vehicle, driver, and passenger-capacity information.
- Managers assign active students to school-local routes and record pickup/drop-off points and assignment dates.
- A student can have only one current route; inactive routes and full routes cannot accept assignments.
- Managers can end assignments; student transport details are shown only to the guardian account explicitly linked to that student.
- Transport changes are school-scoped and audited; changing a student's status away from active ends any current route assignment.

## Phase 14 school events calendar

- School managers schedule published events with date, optional start/end times, location, and description.
- Events may be all-day; timed events require both times and validate that the end follows the start.
- Guardians can view only upcoming published events from schools where they have a linked student and update permission.
- Managers can cancel or republish events; event management is school-scoped and audit logged.

## Phase 15 guardian fee portal

- Guardians can view fee invoices, itemized charges, balances, payment history, and receipt numbers for linked students who allow updates.
- The portal is read-only and exposes no payment references or fee-management actions; staff fee routes remain manager-restricted.
- Invoice data is scoped to the selected student and their school.

## Phase 16 fee collection dashboard

- School finance workspaces summarize invoiced, collected, outstanding, and overdue amounts.
- Managers can review the ten oldest invoices with overdue balances and open each invoice for details.
- Summaries and overdue listings are scoped to the selected school.

## Phase 17 fee invoice CSV export

- School fee managers can download invoice reports as CSV, including term, student, class, due date, billed amount, payments, balance, and status.
- Exports can be filtered by term and are restricted to the selected school.
- Exported text is protected against spreadsheet formula injection.

## Phase 18 attendance reporting

- School managers can review attendance registers and present, late, absent, and excused record totals by class for a selected date range.
- Attendance rates count present and late marks against present, late, and absent marks; excused records are excluded.
- Reports are school-scoped, default to the last seven days, and reject reversed date ranges.

## Phase 19 attendance CSV export

- Managers can download the attendance records for the selected date range from the attendance report.
- Exported rows include date, class, student, admission number, and attendance status, and are limited to the selected school.
- Exports use the report's date-range validation and protect text cells against spreadsheet formula injection.

## Phase 20 student attendance follow-up

- Attendance reports include student-by-class counts and attendance rates for the selected date range.
- Students with the most unexcused absences appear first to support timely follow-up.
- The follow-up table uses the same school manager access control and date filters as the summary report.

## Phase 21 learning workflows

- Managers and assigned teachers can create and publish courses for school class-subject assignments, author lessons with PDF resources, and manage assignments and online exams.
- Exam questions can be added, edited, and removed before any student attempts the exam; question changes are locked after attempts exist so recorded scores remain comparable.
- Learning workspaces list each school's published coursework, lessons, assignments, and online exams by class and subject.
- Student accounts are explicitly linked to student records by school managers, and student learning access requires a current enrollment in the course class.
- Students can read published lesson notes and download attached lesson PDFs for their current classes.
- Students can submit or update written assignment work or a PDF before the due date; teachers and managers can grade submissions with feedback and a maximum-score check.
- Students can take a published multiple-choice exam only during its availability window; answers are scored server-side and only one attempt is allowed per student.
- Assigned teachers and managers can review and grade course work; learning actions remain school-scoped and audit logged.

Run the foundation and Phase 2–21 tests with:

```
python manage.py test apps.accounts apps.organizations apps.students apps.school_structure apps.academics apps.attendance apps.fees apps.learning apps.library apps.communications apps.transport apps.events
python manage.py makemigrations --check --dry-run
python manage.py check
```

PostgreSQL startup and production deployment require Docker/PostgreSQL and deployment-specific secrets, respectively.
#   s c h o o l m a n a g e m e n t s y s t e m  
 