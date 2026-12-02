# Event reminders admin commands

Two DM-only admin commands (server administrators), taking an `<eventId>` (see `/events`):

- `/event-reminders [eventId]`: read-only. Shows which reminders (1 week, 3 days, 1 day, 1 hour)
  were already sent (the `*_notify` flags in Azure Table Storage) and the current reminder window.
  Without an id it lists the reminder states of all future events.
- `/event-notify <eventId>`: posts a reminder embed to `COMMUNITY_EVENTS_CHANNEL_ID` right now.

## Rules

- `/event-notify` never writes to the database (no `update`/`upsert`), so the automatic reminders
  in `community_events/task_bot.py` keep their own state and still fire when due.
- The title uses the real time left (`CommunityEvent.time_remaining`): exact weeks ("2 semanas"),
  otherwise days, then hours, then "menos de 1 hora". Automatic reminders keep their fixed titles.
- Forced sends never mention `@everyone`. Events that already started are rejected.
- Shared code: `admin/_helpers.get_event_or_reply` (admin check, id validation, DAO lookup) and
  `community_events/channel.py` (channel id parsing and lookup, also used by the task).
