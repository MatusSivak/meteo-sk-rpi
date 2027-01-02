package sk.sivak.meteosk;

import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.security.KeyStore;
import java.nio.charset.StandardCharsets;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;

/** Store only the revocable session credential, not the administrator password. */
final class SessionVault {
    static final String ALIAS="meteo-session-key-v1";
    final SharedPreferences prefs;
    SessionVault(SharedPreferences prefs){this.prefs=prefs;}
    private SecretKey key() throws Exception {
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);
        if(ks.containsAlias(ALIAS))return (SecretKey)ks.getKey(ALIAS,null);
        KeyGenerator g=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
        g.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return g.generateKey();
    }
    void save(PinnedClient client){
        if(!client.session.matches("[A-Za-z0-9_-]{43}"))return;
        try{
            Cipher c=Cipher.getInstance("AES/GCM/NoPadding");c.init(Cipher.ENCRYPT_MODE,key());
            c.updateAAD(client.origin.getBytes(StandardCharsets.UTF_8));c.updateAAD(client.pin);
            prefs.edit().putString("iv",Base64.encodeToString(c.getIV(),Base64.NO_WRAP))
              .putString("session",Base64.encodeToString(c.doFinal(client.session.getBytes(StandardCharsets.UTF_8)),Base64.NO_WRAP)).apply();
        }catch(Exception e){clear();}
    }
    String load(PinnedClient client){
        try{
            String value=prefs.getString("session",""),iv=prefs.getString("iv","");
            if(value.isEmpty()||iv.isEmpty())return "";
            Cipher c=Cipher.getInstance("AES/GCM/NoPadding");c.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(iv,Base64.NO_WRAP)));
            c.updateAAD(client.origin.getBytes(StandardCharsets.UTF_8));c.updateAAD(client.pin);
            String token=new String(c.doFinal(Base64.decode(value,Base64.NO_WRAP)),StandardCharsets.UTF_8);
            return token.matches("[A-Za-z0-9_-]{43}")?token:"";
        }catch(Exception e){clear();return "";}
    }
    void clear(){prefs.edit().remove("iv").remove("session").apply();}
}
