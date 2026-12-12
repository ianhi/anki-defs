import { openAndroidAppSettings } from '@/lib/androidHost';
import { Button } from './ui/Button';

/** Opens Android's settings for Defs, where a permission declined for good can be allowed again. */
export function OpenAndroidSettingsButton() {
  return (
    <Button size="sm" variant="outline" onClick={openAndroidAppSettings}>
      Open Android settings
    </Button>
  );
}
