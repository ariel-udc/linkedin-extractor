#!/usr/bin/env python3
import json
import time
import argparse
import getpass
import logging
import sys
import shutil
import os
from urllib.parse import urlparse, parse_qs
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.firefox.options import Options
from webdriver_manager.firefox import GeckoDriverManager
from selenium.webdriver.firefox.service import Service
import config

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    logging.warning("python-dotenv not installed. Install with: pip install python-dotenv")

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

class ProfileContactsExtractor:
    def __init__(self, headless=False, keep_browser_open=False, checkpoint_file=None):
        self.driver = None
        self.headless = headless
        self.keep_browser_open = keep_browser_open
        self.contacts = []
        self.checkpoint_file = checkpoint_file
        self.last_successful_page = 0
        self.processed_urls = set()  # Track which profile URLs we've already extracted
        
    def setup_driver(self):
        try:
            logging.info("Setting up Firefox driver...")

            # Check if Firefox is installed (support both Linux and macOS)
            firefox_paths = [
                "/Applications/Firefox.app/Contents/MacOS/firefox",  # macOS
                "/usr/bin/firefox",  # Linux
                "/usr/bin/firefox-esr",  # Linux ESR
                "/snap/bin/firefox",  # Linux Snap
                "/usr/local/bin/firefox"  # Linux alternative
            ]

            firefox_binary = None
            for path in firefox_paths:
                if os.path.exists(path):
                    firefox_binary = path
                    break

            if not firefox_binary:
                logging.error("Firefox not found. Please install Firefox browser.")
                sys.exit(1)

            logging.info(f"Using Firefox binary: {firefox_binary}")

            firefox_options = Options()
            firefox_options.binary_location = firefox_binary
            
            if self.headless:
                firefox_options.add_argument("--headless")
                
            for option in config.FIREFOX_OPTIONS:
                firefox_options.add_argument(option)
                
            service = Service(GeckoDriverManager().install())
            self.driver = webdriver.Firefox(service=service, options=firefox_options)
            logging.info("Firefox driver setup completed successfully")
            
        except Exception as e:
            logging.error("Failed to setup Firefox driver", exc_info=True)
            raise
        
    def login(self, email, password):
        try:
            logging.info("Navigating to LinkedIn login page...")
            self.driver.get(config.LOGIN_URL)
            
            wait = WebDriverWait(self.driver, config.WAIT_TIMEOUT)
            
            email_field = wait.until(EC.presence_of_element_located((By.ID, "username")))
            password_field = self.driver.find_element(By.ID, "password")
            
            email_field.send_keys(email)
            password_field.send_keys(password)
            
            login_button = self.driver.find_element(By.XPATH, "//button[@type='submit']")
            login_button.click()
            
            logging.info("Waiting for login to complete...")
            
            # Check for verification code requirement
            try:
                # Wait a bit to see if verification is required
                config.random_sleep(2, 4)
                
                # Check for verification code input field
                verification_elements = self.driver.find_elements(By.CSS_SELECTOR, "input[name='pin']")
                if verification_elements:
                    logging.info("Verification code required. Please check your email/phone for the code.")
                    verification_code = input("Enter the verification code: ")
                    
                    verification_field = verification_elements[0]
                    verification_field.send_keys(verification_code)
                    
                    # Submit verification
                    submit_button = self.driver.find_element(By.XPATH, "//button[@type='submit']")
                    submit_button.click()
                    
                    logging.info("Verification code submitted, waiting for completion...")
                    
                # Wait for successful login (global nav appears)
                wait.until(EC.presence_of_element_located((By.CLASS_NAME, "global-nav")))
                logging.info("Login successful!")
                
            except Exception as verification_error:
                # If verification check fails, try to continue with normal login flow
                logging.warning("Verification check failed, attempting normal login flow", exc_info=True)
                wait.until(EC.presence_of_element_located((By.CLASS_NAME, "global-nav")))
                logging.info("Login successful!")
            
        except Exception as e:
            logging.error("Login failed", exc_info=True)
            raise
        
    def is_error_page(self):
        """Detect if we're on a LinkedIn error page"""
        try:
            # Check for common error indicators
            error_indicators = [
                "//h1[contains(text(), 'Oops')]",
                "//h1[contains(text(), 'oops')]",
                "//h1[contains(text(), 'Error')]",
                "//h1[contains(text(), 'error')]",
                "//div[contains(text(), 'Something went wrong')]",
                "//div[contains(text(), 'something went wrong')]",
                "//*[contains(text(), 'Try again')]",
                "//*[contains(text(), 'try again')]"
            ]

            for indicator in error_indicators:
                elements = self.driver.find_elements(By.XPATH, indicator)
                if elements:
                    logging.warning(f"Error page detected with indicator: {indicator}")
                    return True

            return False

        except Exception as e:
            logging.warning(f"Error checking for error page: {e}")
            return False

    def save_checkpoint(self, profile_url, page_number):
        """Save current progress to checkpoint file"""
        if not self.checkpoint_file:
            return

        try:
            os.makedirs(os.path.dirname(self.checkpoint_file), exist_ok=True)

            checkpoint_data = {
                "profile_url": profile_url,
                "last_successful_page": page_number,
                "total_contacts": len(self.contacts),
                "processed_urls": list(self.processed_urls),
                "contacts": self.contacts,
                "saved_at": time.strftime("%Y-%m-%d %H:%M:%S")
            }

            with open(self.checkpoint_file, 'w', encoding='utf-8') as f:
                json.dump(checkpoint_data, f, indent=2, ensure_ascii=False)

            logging.info(f"Checkpoint saved: Page {page_number}, {len(self.contacts)} contacts")

        except Exception as e:
            logging.error(f"Failed to save checkpoint: {e}", exc_info=True)

    def load_checkpoint(self):
        """Load progress from checkpoint file if it exists"""
        if not self.checkpoint_file or not os.path.exists(self.checkpoint_file):
            return None

        try:
            with open(self.checkpoint_file, 'r', encoding='utf-8') as f:
                checkpoint_data = json.load(f)

            self.contacts = checkpoint_data.get('contacts', [])
            self.processed_urls = set(checkpoint_data.get('processed_urls', []))
            self.last_successful_page = checkpoint_data.get('last_successful_page', 0)

            logging.info(f"Checkpoint loaded: Resuming from page {self.last_successful_page + 1}")
            logging.info(f"Already extracted {len(self.contacts)} contacts")

            return checkpoint_data

        except Exception as e:
            logging.error(f"Failed to load checkpoint: {e}", exc_info=True)
            return None

    def navigate_to_profile(self, profile_url):
        try:
            logging.info(f"Navigating to profile: {profile_url}")
            self.driver.get(profile_url)

            # Wait with random delay to appear more human-like
            config.random_sleep(2, 4)
            logging.info("Profile loaded successfully!")

        except Exception as e:
            logging.error("Failed to navigate to profile", exc_info=True)
            raise
            
    def click_contacts_link(self):
        try:
            logging.info("Looking for contacts link...")
            
            # Primary selector - look for the connectionOf URL pattern
            contacts_selectors = [
                "//a[contains(@href, '/search/results/people/?connectionOf=')]",
                "//a[contains(@href, 'connectionOf')]",
                "//a[contains(text(), 'contactos')]",
                "//a[contains(text(), 'contacts')]",
                "//span[contains(text(), 'contactos')]/parent::*/parent::a",
                "//span[contains(text(), 'contacts')]/parent::*/parent::a"
            ]
            
            contacts_link = None
            for selector in contacts_selectors:
                try:
                    logging.info(f"Trying selector: {selector}")
                    elements = self.driver.find_elements(By.XPATH, selector)
                    logging.info(f"Found {len(elements)} elements with selector")
                    
                    for element in elements:
                        if element.is_displayed() and element.is_enabled():
                            contacts_link = element
                            href = element.get_attribute("href")
                            text = element.text
                            logging.info(f"Found contacts link - Text: '{text}', URL: {href}")
                            break
                    if contacts_link:
                        break
                except Exception as selector_error:
                    logging.warning(f"Selector failed: {selector_error}")
                    continue
            
            if not contacts_link:
                logging.error("Contacts link not found. Make sure you're on a profile page.")
                # Try to find all links on the page for debugging
                all_links = self.driver.find_elements(By.TAG_NAME, "a")
                logging.info(f"Found {len(all_links)} total links on the page")
                for link in all_links[:10]:  # Show first 10 links
                    try:
                        href = link.get_attribute("href")
                        text = link.text.strip()
                        if href and ("contact" in href.lower() or "connection" in href.lower()):
                            logging.info(f"Potential contact link: '{text}' -> {href}")
                    except:
                        continue
                raise Exception("Contacts link not found")
            
            # Click the contacts link
            contacts_link.click()

            config.random_sleep(2, 4)

            logging.info("Contacts page loaded successfully!")
            
        except Exception as e:
            logging.error("Failed to click contacts link", exc_info=True)
            raise
            
    def load_all_contacts_with_pagination(self, profile_url):
        try:
            logging.info("Loading all contacts with pagination...")

            # Check if we should resume from checkpoint
            checkpoint_data = self.load_checkpoint()
            page_count = self.last_successful_page + 1 if checkpoint_data else 1

            # If resuming, navigate to the correct page
            if page_count > 1:
                logging.info(f"Resuming from page {page_count}...")
                # Navigate through pages to get to the resume point
                for i in range(1, page_count):
                    config.random_sleep(2, 4)
                    next_button = self._find_next_button()
                    if next_button:
                        self._click_next_button(next_button)
                    else:
                        logging.warning(f"Could not navigate to page {page_count}, starting from page {i}")
                        page_count = i
                        break

            page_retry_count = 0

            while True:
                logging.info(f"Processing page {page_count}...")

                # Wait for current page to load with random delay
                config.random_sleep(3, 6)

                # Check for error page
                if self.is_error_page():
                    logging.warning(f"Error page detected on page {page_count}")

                    if page_retry_count < config.MAX_PAGE_RETRIES:
                        page_retry_count += 1
                        backoff_delay = config.RETRY_BACKOFF_BASE ** page_retry_count
                        logging.info(f"Retry attempt {page_retry_count}/{config.MAX_PAGE_RETRIES} after {backoff_delay}s")

                        # Wait with exponential backoff
                        time.sleep(backoff_delay)

                        # Try to recover: go back, wait, then forward
                        try:
                            logging.info("Attempting recovery: navigating back then forward...")
                            self.driver.back()
                            config.random_sleep(2, 4)
                            self.driver.forward()
                            config.random_sleep(3, 5)

                            # Check if recovery worked
                            if not self.is_error_page():
                                logging.info("Recovery successful! Continuing extraction...")
                                page_retry_count = 0  # Reset retry count
                                continue
                            else:
                                logging.warning("Recovery failed, error page still present")
                                continue

                        except Exception as recovery_error:
                            logging.error(f"Recovery attempt failed: {recovery_error}")
                            continue
                    else:
                        logging.error(f"Max retries ({config.MAX_PAGE_RETRIES}) reached for page {page_count}")
                        logging.info("Saving progress and stopping extraction")
                        self.save_checkpoint(profile_url, page_count - 1)
                        break

                # Extract contacts from current page
                try:
                    self.extract_contacts_from_current_page(page_count)
                    page_retry_count = 0  # Reset retry count on success
                    self.last_successful_page = page_count

                    # Save checkpoint periodically
                    if page_count % config.CHECKPOINT_INTERVAL == 0:
                        self.save_checkpoint(profile_url, page_count)

                except Exception as extract_error:
                    logging.error(f"Failed to extract contacts from page {page_count}: {extract_error}")
                    # Continue to next page even if extraction fails

                # Look for next page button
                next_button = self._find_next_button()

                if next_button:
                    try:
                        logging.info(f"Found next page button, clicking to load page {page_count + 1}...")
                        self._click_next_button(next_button)
                        page_count += 1

                    except Exception as click_error:
                        logging.warning(f"Failed to click next button: {click_error}")
                        break
                else:
                    logging.info("No more pages found. Pagination complete.")
                    break

            # Save final checkpoint
            self.save_checkpoint(profile_url, page_count)
            logging.info(f"Finished loading all contacts. Total pages processed: {page_count}")

        except Exception as e:
            logging.error("Failed to load contacts with pagination", exc_info=True)
            # Save checkpoint before raising exception
            if hasattr(self, 'last_successful_page'):
                self.save_checkpoint(profile_url, self.last_successful_page)
            raise

    def _find_next_button(self):
        """Helper method to find the next page button"""
        try:
            next_selectors = [
                "//button//span/span[contains(text(), 'Next')]/ancestor::button"
            ]

            for selector in next_selectors:
                try:
                    buttons = self.driver.find_elements(By.XPATH, selector)
                    for button in buttons:
                        if button.is_displayed() and button.is_enabled():
                            return button
                except:
                    continue

            return None

        except Exception as e:
            logging.warning(f"Error looking for next button: {e}")
            return None

    def _click_next_button(self, button):
        """Helper method to click next button with random delays"""
        # Scroll to button and click
        self.driver.execute_script("arguments[0].scrollIntoView(true);", button)
        config.random_sleep(0.5, 1.5)
        button.click()

        # Wait for page to load with random delay
        config.random_sleep(3, 6)
            
    def extract_contacts_from_current_page(self, page_number):
        try:
            logging.info(f"Extracting contacts from page {page_number}...")
            
            # Find all LinkedIn profile links first
            profile_links = self.driver.find_elements(By.XPATH, ".//p/a[contains(@href, 'linkedin.com/in/')]")
            logging.info(f"Found {len(profile_links)} profile links on page {page_number}")
            
            page_contacts = 0
            
            for profile_link in profile_links:
                try:
                    profile_url = profile_link.get_attribute("href")
                    
                    if not profile_url:
                        continue

                    # Check if we already have this contact (avoid duplicates)
                    if profile_url in self.processed_urls:
                        continue

                    # Mark this URL as processed
                    self.processed_urls.add(profile_url)
                    
                    # Find the container by going up 3 levels in the DOM hierarchy
                    container = None
                    try:
                        ancestors = profile_link.find_elements(By.XPATH, "./ancestor::*")
                        if len(ancestors) >= 2:
                            container = ancestors[-2]
                    
                    except Exception as container_error:
                        logging.warning(f"Failed to find container for link {profile_url}: {container_error}")
                        container = None
                    
                    # Extract name from the link text
                    name = ""
                    name = profile_link.text.strip()

                    
                    # Extract additional info from container divs (if container found)
                    alternative_name = ""
                    job_position = ""
                    location = ""
                    
                    if container:
                        try:
                            # Get all direct div children of the container
                            divs = container.find_elements(By.XPATH, "./div")
                            ps = container.find_elements(By.XPATH, "./p")
                            if len(ps) > 0:
                                alternative_name = ps[0].text.strip()
                                if alternative_name:
                                    alternative_name = alternative_name
                            if len(ps) > 1:
                                job_position = ps[1].text.strip()
                                if job_position:
                                    job_position = job_position
                            if len(ps) > 2:
                                location = ps[2].text.strip()
                                if location:
                                    location = location
                                    
                        except Exception as div_error:
                            logging.warning(f"Failed to extract div info for {name}: {div_error}")
                    
                    if not name or not profile_url:
                        continue
                    
                    # Create contact data with all extracted information
                    contact_data = {
                        "name": name,
                        "alternative_name": alternative_name,
                        "job_position": job_position,
                        "location": location,
                        "profile_url": profile_url
                    }
                    
                    self.contacts.append(contact_data)
                    page_contacts += 1
                    logging.info(f"Page {page_number} - Extracted: {name} | Alt: {alternative_name} | Job: {job_position} | Location: {location}")
                    
                except Exception as e:
                    logging.warning("Failed to extract data from profile link", exc_info=True)
                    continue
                    
            logging.info(f"Extracted {page_contacts} new contacts from page {page_number}. Total so far: {len(self.contacts)}")
            
        except Exception as e:
            logging.error(f"Failed to extract contacts from page {page_number}", exc_info=True)
            raise
            
    def extract_contacts(self):
        try:
            logging.info("Extracting contact data...")
            
            # Find all LinkedIn profile links directly
            profile_links = self.driver.find_elements(By.XPATH, "//a[contains(@href, 'linkedin.com/in/')]")
            logging.info(f"Found {len(profile_links)} LinkedIn profile links")
            
            for profile_link in profile_links:
                try:
                    # Extract profile URL
                    profile_url = profile_link.get_attribute("href")
                    if not profile_url:
                        continue
                    
                    # Extract name from the link text - look for spans with actual names
                    name = ""
                    
                    # Get all spans within the link
                    spans = profile_link.find_elements(By.TAG_NAME, "span")
                    for span in spans:
                        span_text = span.text.strip()
                        # Look for the actual name (not the "Ver el perfil" text)
                        if (span_text and 
                            not span_text.startswith("Ver el perfil") and 
                            not span_text.startswith("View") and
                            span_text != "• 2º" and 
                            span_text != "Contacto de 2.º grado" and
                            len(span_text) > 2):  # Names should be longer than 2 characters
                            name = span_text
                            break
                    
                    if not name:
                        # Fallback: try to get name from the link text directly
                        link_text = profile_link.text.strip()
                        if link_text and not link_text.startswith("Ver el perfil"):
                            name = link_text
                    
                    if not name or not profile_url:
                        continue  # Skip if we can't find basic info
                    
                    # For now, just extract name and profile URL
                    contact_data = {
                        "name": name,
                        "profile_url": profile_url
                    }
                    
                    self.contacts.append(contact_data)
                    logging.info(f"Extracted contact: {name} | URL: {profile_url}")
                    
                except Exception as e:
                    logging.warning("Failed to extract data from profile link", exc_info=True)
                    continue
                    
            logging.info(f"Extracted {len(self.contacts)} contacts total")
            
        except Exception as e:
            logging.error("Failed to extract contacts", exc_info=True)
            raise
        
    def save_to_file(self, output_file, profile_url):
        try:
            logging.info(f"Saving contacts to {output_file}...")
            
            data = {
                "profile_url": profile_url,
                "total_contacts": len(self.contacts),
                "extracted_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "contacts": self.contacts
            }
            
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
                
            logging.info(f"Successfully saved {len(self.contacts)} contacts to {output_file}")
            
        except Exception as e:
            logging.error("Failed to save contacts to file", exc_info=True)
            raise
        
    def run(self, email, password, profile_url, output_file):
        try:
            self.setup_driver()
            self.login(email, password)
            self.navigate_to_profile(profile_url)

            # Debug pause if keep browser open is enabled
            if self.keep_browser_open:
                logging.info("Browser kept open for debugging. Check the profile page now.")
                input("Press Enter when ready to continue with extraction...")

            self.click_contacts_link()
            self.load_all_contacts_with_pagination(profile_url)
            self.save_to_file(output_file, profile_url)

        except Exception as e:
            logging.error("Application error occurred", exc_info=True)

        finally:
            if self.driver:
                logging.info("Extraction complete. Browser kept open for inspection.")
                input("Press Enter to close browser and exit...")
                self.driver.quit()

def main():
    parser = argparse.ArgumentParser(description="Extract contacts from a LinkedIn profile")
    parser.add_argument("profile_url", help="LinkedIn profile URL")
    parser.add_argument("--output-file", default=None, help="Output JSON file name")
    parser.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    parser.add_argument("--keep-browser-open", action="store_true", help="Keep browser open after completion for debugging")
    parser.add_argument("--resume", action="store_true", help="Resume from previous checkpoint if available")
    parser.add_argument("--checkpoint-file", default=None, help="Custom checkpoint file path")

    args = parser.parse_args()

    # Generate output filename if not provided
    if not args.output_file:
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        args.output_file = f"profile_contacts_{timestamp}.json"

    # Set up checkpoint file
    checkpoint_file = None
    if args.resume or args.checkpoint_file:
        if args.checkpoint_file:
            checkpoint_file = args.checkpoint_file
        else:
            # Generate checkpoint filename from profile URL
            profile_id = args.profile_url.split('/')[-1] or args.profile_url.split('/')[-2]
            os.makedirs(config.CHECKPOINT_DIR, exist_ok=True)
            checkpoint_file = os.path.join(config.CHECKPOINT_DIR, f"checkpoint_{profile_id}.json")

        logging.info(f"Checkpoint file: {checkpoint_file}")

    # Try to get credentials from environment variables
    email = os.getenv('LINKEDIN_EMAIL')
    password = os.getenv('LINKEDIN_PASSWORD')

    if email and password:
        logging.info("Using credentials from .env file")
    else:
        logging.info("No .env file found or credentials missing, asking for manual input")
        if not email:
            email = input("Enter your LinkedIn email: ")
        if not password:
            password = getpass.getpass("Enter your LinkedIn password: ")

    extractor = ProfileContactsExtractor(
        headless=args.headless,
        keep_browser_open=args.keep_browser_open,
        checkpoint_file=checkpoint_file
    )
    extractor.run(email, password, args.profile_url, args.output_file)

if __name__ == "__main__":
    main()