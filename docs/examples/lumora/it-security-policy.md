# Lumora Robotics: IT Security Policy (v4, effective 1 September 2026)

Fictional example data for testing.

## Passwords and sign-in

Passwords must be at least 14 characters long. Password managers are allowed and encouraged;
the company standard is Bitwarden. Passwords are no longer rotated on a schedule; change one only
if you suspect it is compromised. Multi-factor authentication (MFA) is mandatory for email, VPN,
GitHub and the HR portal. SMS codes are not accepted as MFA; use an authenticator app or a hardware key.

## Laptops and devices

All laptops must use full-disk encryption: LUKS on Linux, FileVault on macOS, BitLocker on Windows.
Screens must lock automatically after 5 minutes of inactivity.
USB storage drives are blocked on company laptops; use the shared drive to move files.
Personal phones may access email only through the managed Outlook app.

## Remote access

Remote access to internal systems is only allowed through the company WireGuard VPN.
Public Wi-Fi is allowed only with the VPN switched on.

## Incidents

Report a lost device, phishing email or suspected breach within 1 hour to the security team
(security@lumora.example, phone extension 4040). Do not try to investigate a breach yourself.
The on-call security engineer responds within 15 minutes during office hours and within 1 hour at night.

## Software

Only software from the approved catalogue may be installed. Requests for new software go through
the IT portal and are reviewed within 3 working days.
