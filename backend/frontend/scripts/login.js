import utils from './utils.js';

document.addEventListener('DOMContentLoaded', function() {//waiting until the entire html document is loaded

  const loginForm = document.getElementById('loginForm');
  const emailInput = document.getElementById('email');
  const passwordInput = document.getElementById('password');
  const rememberMeCheckbox = document.getElementById('rememberMe');
  const successMessage = document.getElementById('successMessage');
  const googleLoginButton = document.querySelector('.btn-google-login');
  const togglePassword = document.getElementById('togglePassword');

  // Setup password toggle functionality
  togglePassword.addEventListener('click', function() {
    const type = passwordInput.getAttribute('type') === 'password' ? 'text' : 'password';
    passwordInput.setAttribute('type', type);
    
    // Toggle the eye icon
    const icon = this.querySelector('i');
    icon.className = type === 'password' ? 'fas fa-eye-slash' : 'fas fa-eye';
  });

  // Also toggle password when user presses Enter or Space on the toggle button
  togglePassword.addEventListener('keydown', function(e) {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      this.click();
    }
  });

  if (localStorage.getItem('rememberedEmail')){//3nd l user 
      emailInput.value = localStorage.getItem('rememberedEmail');
      rememberMeCheckbox.checked = true;
  }


  emailInput.addEventListener('input', function() {
      if (!utils.validateEmail(this.value) && this.value !== '') {
          this.classList.add('error');
      } else {
          this.classList.remove('error');
      }
  });

  loginForm.addEventListener('submit', async function(e) {//e: object automatically passed by the browser
      e.preventDefault();//lemme handle

      let isValid = true;

      if (!utils.validateEmail(emailInput.value)) {
          emailInput.classList.add('error');
          isValid = false;
      } else {
          emailInput.classList.remove('error');
      }

      if (passwordInput.value.trim() === '') {//trim: remove whitespaces from beginning and end
          passwordInput.classList.add('error');
          isValid = false;
      } else {
          passwordInput.classList.remove('error');
      }

      if (!isValid) return;

      if (rememberMeCheckbox.checked) {
          localStorage.setItem('rememberedEmail', emailInput.value);
      } else {
          localStorage.removeItem('rememberedEmail');
      }

      
      const button = this.querySelector('button[type="submit"]');//look for the BUTTON
      button.classList.add('loading');
      button.disabled = true;

      try {
        const { access_token } = await utils.api('/auth/login', {
          method: 'POST',
          auth: false,
          // The API expects OAuth2 form fields.
          body: new URLSearchParams({ username: emailInput.value, password: passwordInput.value }),
        });
        utils.setAuthToken(access_token);
        window.location.href = utils.nextPage();
      } catch (error) {
        utils.showNotification(error.message, 'error');
        button.classList.remove('loading');
        button.disabled = false;
      }
    
  });


});
