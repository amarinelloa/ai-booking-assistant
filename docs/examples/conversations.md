# Example conversations

These show what the assistant does in the most common situations. They are
illustrations, not recordings: the model's exact wording changes from run to
run. Tool calls the agent makes behind the scenes are shown in *italics*.

The examples assume today is **Monday, 2026-05-11** and that you have loaded the
demo client with `python scripts/seed_demo_data.py`.

---

## 1. Asking a general question

> **You:** How much is a first consultation?
>
> *search_knowledge_base("price initial consultation") → services.md*
>
> **Assistant:** An initial consultation takes 60 minutes and costs 75 EUR.
> It's a first meeting to understand your needs, review your situation and
> agree on next steps. Would you like to book one?

If the knowledge base has no answer, the assistant says so instead of
guessing:

> **You:** Do you have parking?
>
> **Assistant:** Sorry, I don't have that information. You can contact the
> us directly at hello@example.com.

---

## 2. Booking a new appointment

> **You:** I'd like to book a consultation next Wednesday.
>
> *check_availability("2026-05-13") → ["09:00", "10:00", "14:00", "16:00"]*
>
> **Assistant:** Here are the free times on Wednesday, May 13:
> [09:00] [10:00] [14:00] [16:00]

The `[btn:HH:MM]` markers the model writes become clickable buttons in the chat.

> **You:** *(clicks 10:00)*
>
> **Assistant:** Great. To book it, I need your first name, last name, and a phone number or email.
>
> **You:** Sam Rivera, +1 555 0199
>
> *update_client_data(first_name="Sam", last_name="Rivera", phone="+1 555 0199")*
>
> **Assistant:** Thanks, Sam. Shall I book Wednesday, May 13 at 10:00?
>
> **You:** Yes please.
>
> *book_appointment("2026-05-13", "10:00", "Sam Rivera") → SUCCESS*
>
> **Assistant:** Done! You're booked for Wednesday, May 13 at 10:00. Would you
> like a confirmation email with a calendar invite?

---

## 3. Logging in to the private area

> **You:** When is my next appointment?
>
> *private_area_status() → LOGGED_OUT*
>
> **Assistant:** I can check that in your private area. What's your user number?
> (It looks like U000001.)
>
> **You:** U000001
>
> *log_in(user_number="U000001") → number saved, ask for password*
>
> **Assistant:** Thanks. Now please enter your password.

The chat input switches to a hidden password field here, because the agent's
message ended with `[input:password]`.

> **You:** ••••••••
>
> *log_in(password="…") → SUCCESS: logged in as Jordan Demo*
>
> *get_my_appointments() → 1. 2026-05-14 at 11:00*
>
> **Assistant:** Welcome, Jordan. Your next appointment is Thursday, May 14 at 11:00.

---

## 4. Rescheduling

> **You:** Can I move it to Friday afternoon?
>
> *check_availability("2026-05-15") → ["13:00", "15:00"]*
>
> **Assistant:** On Friday, May 15 I have: [13:00] [15:00]
>
> **You:** 15:00
>
> **Assistant:** Just to confirm: move your appointment from Thursday, May 14 at
> 11:00 to Friday, May 15 at 15:00?
>
> **You:** Yes.
>
> *reschedule_appointment("2026-05-14", "11:00", "2026-05-15", "15:00") → SUCCESS*
>
> **Assistant:** All set, your appointment is now on Friday, May 15 at 15:00.
> Shall I send the updated invite to your saved email address?

---

## 5. Reading private client notes

> **You:** What did we agree at my last session?
>
> *get_personal_profile() → U000001.md*
>
> **Assistant:** At your session on 15/03/2026 we reviewed your online-shop
> idea and budget. You agreed to compare three shop platforms and draft a
> pricing sheet, and the team will share a launch checklist. Your next
> recommended session is on 15/09/2026.

The notes are only read after login, and only the logged-in client's own file.

---

## 6. Handing a case over to the team

> **You:** I was charged twice for my last session, can someone call me?
>
> **Assistant:** I'm sorry about that. I can't fix it from here, but I can ask the
> team to get in touch. Shall I create a follow-up request for them?
>
> **You:** Yes.
>
> *create_follow_up_task(reason="Double charge on invoice", conversation_summary="…") → SUCCESS*
>
> **Assistant:** Done. The team has your request and will contact you soon.
