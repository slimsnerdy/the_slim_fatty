import logging
from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.core.mail import EmailMessage, BadHeaderError
from django.shortcuts import render, redirect
from .forms import ContactForm, DivErrorList

logger = logging.getLogger(__name__)


def get_client_ip(request):
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        ip = x_forwarded_for.split(',')[0].strip()
    else:
        ip = request.META.get('REMOTE_ADDR', '')
    return ip or 'unknown'


def contactView(request):
    if request.method == 'GET':
        form = ContactForm()
        return render(request, 'contact.html', {'form': form})

    form = ContactForm(request.POST)
    if not form.is_valid():
        return render(request, 'contact.html', {'form': form})

    client_ip = get_client_ip(request)

    # 1. Bot & Spam protection check
    if form.is_spam():
        logger.warning("Spam detected in contact form submission from IP: %s", client_ip)
        messages.success(request, 'Transmission received 💬')
        return redirect('home')

    # 2. Rate limit check (max 3 submissions per hour per IP)
    rate_limit_key = f"contact_ratelimit_{client_ip}"
    if not settings.DEBUG:
        submission_count = cache.get(rate_limit_key, 0)
        if submission_count >= 3:
            logger.warning("Contact form rate limit exceeded for IP: %s", client_ip)
            messages.error(request, 'You have sent too many messages recently. Please try again later.')
            return render(request, 'contact.html', {'form': form})

    # 3. Format message and subject
    first_name = form.cleaned_data['first_name'].strip()
    last_name = (form.cleaned_data.get('last_name') or '').strip()
    from_email = form.cleaned_data['from_email'].strip()
    raw_subject = (form.cleaned_data.get('subject') or '').strip()
    message_text = form.cleaned_data['message'].strip()

    full_name = f"{first_name} {last_name}".strip() if last_name else first_name

    if raw_subject:
        subject_text = raw_subject
    else:
        subject_text = f"Contact form message from {full_name}"

    subject = f"[The Slim Fatty] {subject_text}"

    divider = "-" * 40
    body = (
        f"Name: {full_name}\n"
        f"Email: {from_email}\n"
        f"Subject: {subject_text}\n"
        f"{divider}\n\n"
        f"{message_text}\n"
    )

    from_addr = getattr(settings, 'DEFAULT_FROM_EMAIL', None) or 'hello@theslimfatty.com'

    email = EmailMessage(
        subject=subject,
        body=body,
        from_email=from_addr,
        to=[from_addr],
        reply_to=[from_email],
    )

    try:
        email.send(fail_silently=False)
    except BadHeaderError:
        logger.error("BadHeaderError when sending contact email from IP %s", client_ip)
        messages.error(request, 'Invalid header found. Please check your inputs and try again.')
        return render(request, 'contact.html', {'form': form})
    except Exception as e:
        logger.exception("Failed to send contact email from IP %s: %s", client_ip, e)
        messages.error(request, 'An error occurred while sending your message. Please try again later.')
        return render(request, 'contact.html', {'form': form})

    # Increment rate limit cache on successful submission
    if cache.get(rate_limit_key) is None:
        cache.set(rate_limit_key, 1, timeout=3600)
    else:
        try:
            cache.incr(rate_limit_key)
        except ValueError:
            cache.set(rate_limit_key, 1, timeout=3600)

    messages.success(request, 'Transmission received 💬')
    return redirect('home')