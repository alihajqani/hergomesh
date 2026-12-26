# The web app of the city

## Why

The chat is a good place to play and a poor place to see a city. The owner wanted something more attractive, chose the text-first pixel design out of six samples, and asked that each player can choose the colour. The game is not only about heists: any goal that a player writes must look at home on the page.

## Approach

The page is another way in, not another game. `web/server.py` runs inside the bot's process and calls `App.callback` and `App.private_message`, as Telegram does. `web/stage.py` stands between the App and Telegram: messages that a player causes from the page go to the page, all others go on to Telegram.

Rejected: a web game with its own rules and screens. Every change to the game would have to be made twice, and the two would drift apart.

## Decisions

- **Nothing on the page is made for one scene.** `web/state.py` gives the job, the offers, the news and the people as data. `static/pixels.js` draws a face or a street from the hash of a name.
- **Only what the player may know** is in the state: no Telegram ids, no secrets that were not found, and not even the number of hidden obstacles, only that there is more.
- **Telegram's signature is the login.** No password and no cookie, so no other site can act for a player.
- **Long polling, not a WebSocket.** It passes through every proxy, and a lost connection needs no special case.
- **No script from outside.** `telegram-web-app.js` is on telegram.org, which is often blocked for our players. The few calls that we need are in `app.js`.
- **The page gives each action a number**, and gets it back with everything that comes out of it. So the answer of a mission does not mix with a plan that is still running.
- **A tap on the page can hold any number**, unlike a button in Telegram. A heist can be joined from the page only in the player's own neighborhood; the other buttons already checked who may use them.
- **The bars give way to the city.** Nothing hangs over what can be read, and while a phone's keyboard is open the menu and the moves step aside. Text is 14px; only the box to write in stays 16px, because an iPhone zooms into anything smaller.
- **Telegram says how much of the page is seen.** A sheet that is not fully open shows less than the page's own height, so `app.js` listens to `viewport_changed`. Without that event the page takes the full height, as before.

## When something breaks

| What | State | What the player sees | What they can do |
|---|---|---|---|
| A double tap | done once | one answer | go on |
| The page is closed while the referee thinks | the plan ends as usual | the story, in Telegram | open the page again |
| The bot restarts | `recover()` gives the energy back, as in the chat | a red line, then the city again; the notice comes in Telegram | play again |
| No connection | nothing was sent | a red line; the text stays in the box | send again |
| The page is older than two days | nothing changes | "close it and open it again" | open it from the bot |
| The code fails in the middle | as in the chat | "something broke", and the owner gets an alarm | try again |

An answer that arrives in the first 40 seconds after the page was closed waits on the page, not in Telegram. The player finds it when they open the page within the hour.
