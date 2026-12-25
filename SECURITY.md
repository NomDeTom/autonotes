# Security

Please report a vulnerability privately, not in a public issue: open the repository's **Security** tab and
choose **Report a vulnerability**. Say which version or commit you used and how to reproduce it; if a file is
needed, a small made-up one is best.

Only the latest release and `main` get fixes.

autonotes reads PDFs and vendor tables, which are untrusted input. A file that makes it run code, write outside
the vault, its cache or its state folder, or send data anywhere is a vulnerability. A file that is read wrongly
is an ordinary bug: open an issue.
