import re
import time
from django import forms
from django.core.signing import TimestampSigner, BadSignature, SignatureExpired
from django.forms.utils import ErrorList, ErrorDict
from turnstile.fields import TurnstileField


class ContactForm(forms.Form):
    SUBJECT_CHOICES = [
        ('', "What's the ping about?"),
        ('Recipe Question', 'Recipe Question'),
        ('Recipe Request', 'Recipe Request'),
        ('Site Feedback', 'Site Feedback'),
        ('Collaboration', 'Collaboration'),
        ('Just Saying Hi!', 'Just Saying Hi!'),
    ]

    first_name = forms.CharField(
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'your name',
            'autocomplete': 'name',
            'aria-label': 'Your name',
        }),
        required=True,
    )
    last_name = forms.CharField(
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'last name'}),
        required=False,
    )
    from_email = forms.EmailField(
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'your email',
            'autocomplete': 'email',
            'aria-label': 'Your email',
        }),
        required=True,
    )
    subject = forms.ChoiceField(
        choices=SUBJECT_CHOICES,
        widget=forms.Select(attrs={
            'class': 'form-control',
            'aria-label': "What's the ping about?",
        }),
        required=False,
    )
    message = forms.CharField(
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'placeholder': 'your message',
            'rows': 5,
            'aria-label': 'Your message',
        }),
        required=True,
    )
    # Off-screen honeypot field for bot detection
    website = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'style': 'position:absolute;left:-9999px;width:1px;height:1px;',
            'tabindex': '-1',
            'aria-hidden': 'true',
            'autocomplete': 'off',
        }),
    )
    # Signed timestamp field
    form_ts = forms.CharField(
        required=False,
        widget=forms.HiddenInput(),
    )
    turnstile = TurnstileField(theme='auto', size='flexible')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            signer = TimestampSigner()
            self.fields['form_ts'].initial = signer.sign(str(time.time()))

    def clean_email(self):
        email = (self.cleaned_data.get('from_email') or '').strip()
        if not re.search(r'\.[a-zA-Z]{2,6}$', email):
            raise forms.ValidationError(
                'Please enter a valid email address with a standard domain (e.g., .com, .org).'
            )
        return email

    def clean_from_email(self):
        return self.clean_email()

    def is_spam(self):
        # 1. Honeypot check: website field must be empty
        website = (
            self.cleaned_data.get('website')
            if hasattr(self, 'cleaned_data')
            else self.data.get('website')
        )
        if website:
            return True

        # 2. Timestamp check: must be valid, not expired (< 7200s), and not submitted < 3s
        form_ts = (
            (self.cleaned_data.get('form_ts') if hasattr(self, 'cleaned_data') else None)
            or self.data.get('form_ts')
        )
        if not form_ts:
            return True

        try:
            signer = TimestampSigner()
            orig_ts = signer.unsign(form_ts, max_age=7200)
            created_at = float(orig_ts)
            elapsed = time.time() - created_at
            if elapsed < 3:
                return True
        except (BadSignature, SignatureExpired, ValueError, TypeError):
            return True

        return False


class DivErrorDict(ErrorDict):
    template_name = 'django/forms/errors/dict/text.txt'


class DivErrorList(ErrorList):
    template_name = 'django/forms/errors/list/text.txt'