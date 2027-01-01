# Step 6: deploy

Do a first version right after step 1, then redeploy after each step.

- One Linux server with Docker Compose: `db` (named volume), `app` (backend), `web` (Next.js), `caddy` for HTTPS. Caddy sends `/api/*`, `/events` and `/health` to `app` and everything else to `web`. Set `SITE_ADDRESS` to the host name and publish ports 80 and 443. Use `restart: unless-stopped`. Without a domain, use an sslip.io host name for the server's IP.
- The event API URL must answer directly, without a redirect. Submit the https address.
- Secrets only in the server's `.env`. Database data must survive a restart and a redeploy.
- A short `deploy` script: pull, build, migrate, restart, check `/health` and that the sign-in page opens.
- To test the deployed version, add the Test Runner as a service in an optional `test` profile, on the internal network only. Then `CITY_URL` is `http://test-runner:12027` and the team URL is `http://app:9000/events`. I open its dashboard through an SSH tunnel.
- Changing `CITY_URL` and `CITY_KEY` to the Evaluator must need only an edit of `.env` and a restart. Prepared documents and rules stay valid.

Ask me for the server's IP address and SSH details. Write the stop and restart commands in README.
