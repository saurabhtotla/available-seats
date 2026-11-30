# Library Seat Manager

Streamlit app for managing 70 library seats.

## Features
- Public student page shows only seat number and status (available/occupied/blocked).
- Student names are stored in a separate private Supabase table.
- Admin can assign/change student names and set seat status.
- Search student names in admin panel.

## Setup

1. Create a Supabase project.
2. Open Supabase **SQL Editor** and run `supabase_setup.sql`.
3. In Supabase Project Settings > API, copy:
   - Project URL
   - `service_role` key (keep secret; never publish it)
4. In your Streamlit app repository, create `.streamlit/secrets.toml` using the example file.
5. Replace the URL, service role key, and admin password.
6. Install dependencies:
   `pip install -r requirements.txt`
7. Run locally:
   `streamlit run app.py`

## Deploy to Streamlit Community Cloud

1. Upload `app.py`, `requirements.txt`, and `supabase_setup.sql` to a private or public GitHub repository.
2. Create a new app in Streamlit Community Cloud and select `app.py`.
3. In the app's **Settings > Secrets**, paste the contents of `.streamlit/secrets.toml` (without the `.example` suffix).
4. Deploy.

## Security notes
- Never commit `.streamlit/secrets.toml` or expose the service-role key.
- Add `.streamlit/secrets.toml` to `.gitignore`.
- The public page queries only `seat_status`, which has no student-name field.
- Admin authentication is a simple password gate. Use a strong password and do not share it.
- This starter app uses the service-role key server-side for admin operations. Streamlit secrets are not sent to the browser.
