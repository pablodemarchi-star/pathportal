import unittest
from io import BytesIO
from unittest.mock import MagicMock,patch
from PIL import Image
from app.staff_monitoring_photo import profile_photo,MAX_BYTES

PUBLIC=[(2,1,6,'',('93.184.216.34',443))]
PRIVATE=[(2,1,6,'',('127.0.0.1',443))]


class ProfilePhotoTest(unittest.TestCase):
    def response(self, payload):
        response=MagicMock();response.status=200;response.getheader.return_value=None
        response.read.return_value=payload
        return response

    def test_missing_or_non_https_photo_falls_back_without_a_request(self):
        with patch('app.staff_monitoring_photo.PublicHTTPSConnection') as connection:
            for url in [None,'','http://photos.example/a.jpg','file:///tmp/photo.png','https://u:p@photos.example/a']:
                self.assertIsNone(profile_photo(url))
            connection.assert_not_called()

    def test_private_network_is_never_contacted_including_redirects(self):
        with patch('app.staff_monitoring_photo.socket.getaddrinfo',return_value=PRIVATE),patch('app.staff_monitoring_photo.PublicHTTPSConnection') as connection:
            self.assertIsNone(profile_photo('https://127.0.0.1/secret'))
            connection.assert_not_called()
        redirect=MagicMock();redirect.status=302;redirect.getheader.return_value='https://localhost/private'
        with patch('app.staff_monitoring_photo.socket.getaddrinfo',side_effect=[PUBLIC,PRIVATE]),patch('app.staff_monitoring_photo.PublicHTTPSConnection') as connection:
            connection.return_value.getresponse.return_value=redirect
            self.assertIsNone(profile_photo('https://photos.example/redirect'))
            self.assertEqual(connection.call_count,1)

    def test_image_is_cropped_and_metadata_removed_and_download_is_bounded(self):
        original=Image.new('RGB',(400,300),'#00506b');data=BytesIO();original.save(data,format='PNG')
        with patch('app.staff_monitoring_photo.socket.getaddrinfo',return_value=PUBLIC),patch('app.staff_monitoring_photo.PublicHTTPSConnection') as connection:
            response=self.response(data.getvalue());connection.return_value.getresponse.return_value=response
            output=profile_photo('https://photos.example/a.png')
            self.assertIsNotNone(output)
            image=Image.open(BytesIO(output));self.assertEqual(image.size,(256,256));self.assertFalse(image.getexif())
            response.read.assert_called_once_with(MAX_BYTES+1)
            response.read.return_value=b'x'*(MAX_BYTES+1)
            self.assertIsNone(profile_photo('https://photos.example/large.png'))
            response.read.return_value=b'not an image'
            self.assertIsNone(profile_photo('https://photos.example/not-an-image'))
