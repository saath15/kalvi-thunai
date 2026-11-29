# Home page data (signed-in student, own rows only)

`GET /api/progress/subjects`

    {"subjects":[{"subject":"science","available":true,"class":8,"units_total":23,"units_touched":2,
      "recent":[{"unit_no":2,"title":"...","page":14,"topic_id":"c8-2.1","progress":0.0,"last_opened":1764400000}],
      "start_here":[]}, {"subject":"maths","available":false,"units_total":0,"recent":[],"start_here":[]}]}

`recent` holds up to 3 units, newest first, from teach-backs and chats. With nothing opened yet,
`start_here` holds the first two units. `topic_id` is where "continue" opens (may be null).

`GET /api/progress/charts`

    {"today":"2026-11-29","streak":1,
     "week":[{"date":"...","day":"Mon","minutes":10,"is_today":false} x7, oldest first],
     "week_minutes_total":10,"last_week_minutes":0,
     "subjects":[{"subject":"science","explained":3,"total":420,"available":true}, ...],
     "mastery":{"strong":1,"getting_there":0,"needs_practice":1},
     "buckets":{"strong":[{"topic_id":"c8-1.2","title":"..."}],"getting_there":[],"needs_practice":[]},
     "weekly":[{"week_start":"...","explained":0} x6, oldest first]}

Everything is zero or empty for a new student: show the friendly empty states.
