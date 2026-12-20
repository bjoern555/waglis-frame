-- Day the photo was taken (from EXIF, read in the browser), YYYY-MM-DD or NULL.
ALTER TABLE images ADD COLUMN taken TEXT;
