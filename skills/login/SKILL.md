---
name: login
description: Signs in to FreshBooks in the browser, or switches to another FreshBooks account.
disable-model-invocation: true
---

# Sign in to FreshBooks

This plugin only works in Claude Code. If the `timesheet_login` tool is not available, say so and stop.

1. Tell the user a FreshBooks tab is about to open in their browser, where they sign in and press **Allow**. Then call `timesheet_login`. If the user asked to switch accounts, pass `restart: true`.
2. Read the result:
   - **Signed in**: say who is signed in. If `timesheet_status` reports missing config, continue with step 3.
   - **Waiting**: the user has not finished yet. Show the link from the result in case no tab opened, wait until they say they finished, then call `timesheet_login` again.
   - **Already signed in**: say so, and mention `/freshbooks-timesheet:login` can switch accounts if they ask.
   - **Not available** (no sign-in relay in this version): explain they need their own FreshBooks app and follow step 3 of `/freshbooks-timesheet:setup`.
   - **Failed**: show the error and offer to try again.
3. Call `timesheet_discover`. Show the businesses, and for the chosen one its projects and services. Ask which project to log time to, which service the standup uses and which the General entry uses. Then call `timesheet_configure` with those ids.
4. Never ask for passwords, codes or tokens in the chat: the sign-in happens only in the browser.
