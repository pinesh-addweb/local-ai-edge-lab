# Example: Smart Office FAQ

This is an example document for the "answer from my docs" (RAG) feature.
Replace it with your own files: put them in `docs/` (or set `RAG_DOCS` in `.env`) and run `make index`.

## Office hours and access

The office is open Monday to Friday, 9:00 to 18:00. On Saturdays it opens 10:00 to 14:00.
Staff badges work at the main door 24/7. Visitors must sign in at reception and wear a visitor badge.

## Wi-Fi

The staff network is called `Office-Staff`. The guest network is `Office-Guest`, and its
password changes every Monday; reception has the current one.
IoT devices (ESP32 boards, sensors, smart plugs) must use the separate `Office-IoT` network.

## Meeting rooms

There are three meeting rooms: Everest (10 people, has a projector), Kilimanjaro (6 people)
and Fuji (4 people, phone booth). Book rooms in the shared calendar at least 1 hour before.

## Lights and heating

Lights turn off automatically at 20:00. Say "turn on the meeting room lights" to the voice
assistant to switch them back on. Heating is set to 22°C during office hours and 16°C at night.
To report a broken device, email facilities with the room name and the device.

## Deployment procedure

1. Run the test suite: `make test`.
2. Ask a second developer to review the change.
3. Deploy to staging first, check it for 30 minutes, then deploy to production.
Never deploy on Friday after 15:00.

## Who to contact

- IT problems: the IT help desk, extension 201.
- Facilities (lights, heating, doors): extension 305.
- Emergencies: call 112, then inform reception.
